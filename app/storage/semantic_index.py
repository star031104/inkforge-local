"""Optional vector index beside the FTS corpus (semantic recall).

Vectors are a rebuildable cache keyed by ``(project, source, kind, model)``
and the document's content hash; the project JSON stays the source of truth.
The table is created on first use, so databases without it keep working and
older versions simply ignore it.  Results go through the same chapter and
validity filters as the FTS search, so semantic recall can never surface a
fact from the chapter being written or later.
"""
from __future__ import annotations

import hashlib
from array import array
from typing import Any

EMBEDDING_TABLE = """
CREATE TABLE IF NOT EXISTS search_embeddings (
    project_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    model TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (project_id, source_id, kind, model)
)
"""
RRF_K = 60


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _pack(vector: list[float]) -> bytes:
    return array("f", vector).tobytes()


def _unpack(blob: bytes) -> array:
    values = array("f")
    values.frombytes(bytes(blob))
    return values


def reciprocal_rank_fusion(
    lexical: list[dict[str, Any]], semantic: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    """Merge two ranked lists (RRF, k=60); keys are ``(source_id, kind)``."""
    scores: dict[tuple[str, str], float] = {}
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for ranked, origin in ((lexical, "fts5"), (semantic, "semantic")):
        for position, item in enumerate(ranked):
            key = (str(item.get("source_id", "")), str(item.get("kind", "")))
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + position + 1)
            if key in items:
                items[key]["origin"] = "fts5+semantic"
                items[key]["rank"] = max(float(items[key].get("rank", 0) or 0), float(item.get("rank", 0) or 0))
            else:
                items[key] = {**item, "origin": origin}
    ordered = sorted(scores, key=lambda key: scores[key], reverse=True)
    return [items[key] for key in ordered[:limit]]


class SemanticIndexMixin:
    def _ensure_embedding_table(self, db: Any) -> None:
        db.execute(EMBEDDING_TABLE)

    def _visible_documents(self, db: Any, project_id: str, current_number: int) -> list[Any]:
        return db.execute(
            """
            SELECT source_id, kind, title, content, tags, chapter_number,
                   valid_from, valid_until, visibility
            FROM search_documents_fts
            WHERE project_id = ?
              AND (CAST(chapter_number AS INTEGER) = 0 OR CAST(chapter_number AS INTEGER) < ?)
              AND (CAST(valid_from AS INTEGER) = 0 OR CAST(valid_from AS INTEGER) <= ?)
              AND (CAST(valid_until AS INTEGER) = 0 OR CAST(valid_until AS INTEGER) >= ?)
            """,
            (project_id, current_number, current_number, current_number),
        ).fetchall()

    def missing_embeddings(
        self, project_id: str, model: str, current_chapter_number: int, limit: int = 64
    ) -> list[dict[str, str]]:
        """Visible documents whose vector is absent or stale (``limit`` at most)."""
        if not self.fts_enabled:
            return []
        current = max(1, int(current_chapter_number or 1))
        with self._connect() as db:
            self._ensure_embedding_table(db)
            stored = {
                (str(row["source_id"]), str(row["kind"])): str(row["content_hash"])
                for row in db.execute(
                    "SELECT source_id, kind, content_hash FROM search_embeddings WHERE project_id = ? AND model = ?",
                    (project_id, model),
                )
            }
            missing = []
            for row in self._visible_documents(db, project_id, current):
                text = f"{row['title']}\n{row['content']}"
                key = (str(row["source_id"]), str(row["kind"]))
                if stored.get(key) != _hash(text):
                    missing.append({"source_id": key[0], "kind": key[1], "text": text})
                    if len(missing) >= limit:
                        break
        return missing

    def store_embeddings(
        self, project_id: str, model: str, items: list[dict[str, str]], vectors: list[list[float]]
    ) -> int:
        rows = [
            (project_id, item["source_id"], item["kind"], model, _hash(item["text"]), _pack(vector))
            for item, vector in zip(items, vectors)
            if vector
        ]
        with self.lock, self._connect() as db:
            self._ensure_embedding_table(db)
            db.executemany(
                """
                INSERT INTO search_embeddings(project_id, source_id, kind, model, content_hash, vector)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_id, source_id, kind, model) DO UPDATE SET
                    content_hash = excluded.content_hash, vector = excluded.vector
                """,
                rows,
            )
        return len(rows)

    def semantic_search(
        self,
        project_id: str,
        query_vector: list[float],
        model: str,
        current_chapter_number: int,
        limit: int = 24,
        min_similarity: float = 0.25,
    ) -> list[dict[str, Any]]:
        if not self.fts_enabled or not query_vector:
            return []
        current = max(1, int(current_chapter_number or 1))
        with self._connect() as db:
            self._ensure_embedding_table(db)
            vectors = {
                (str(row["source_id"]), str(row["kind"])): (str(row["content_hash"]), row["vector"])
                for row in db.execute(
                    "SELECT source_id, kind, content_hash, vector FROM search_embeddings WHERE project_id = ? AND model = ?",
                    (project_id, model),
                )
            }
            documents = self._visible_documents(db, project_id, current)
        scored = []
        for row in documents:
            key = (str(row["source_id"]), str(row["kind"]))
            stored = vectors.get(key)
            if not stored or stored[0] != _hash(f"{row['title']}\n{row['content']}"):
                continue
            vector = _unpack(stored[1])
            if len(vector) != len(query_vector):
                continue
            similarity = sum(a * b for a, b in zip(vector, query_vector))
            if similarity >= min_similarity:
                scored.append((similarity, row))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "source_id": str(row["source_id"]),
                "kind": str(row["kind"]),
                "title": str(row["title"]),
                "content": str(row["content"]),
                "tags": str(row["tags"]),
                "chapter_number": int(row["chapter_number"] or 0),
                "valid_from": int(row["valid_from"] or 0),
                "valid_until": int(row["valid_until"] or 0),
                "visibility": str(row["visibility"] or "objective"),
                "rank": round(similarity * 4, 4),
                "similarity": round(similarity, 4),
                "origin": "semantic",
            }
            for similarity, row in scored[: max(1, int(limit))]
        ]
