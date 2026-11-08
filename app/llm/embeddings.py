"""Optional ``/embeddings`` client for semantic recall.

Off unless the author fills ``settings.embedding_model``.  The request goes
to the same OpenAI-compatible base URL as the writing model (llama.cpp with
``--embeddings``, vLLM, Ollama and most cloud gateways expose it).  Callers
treat every failure as "no semantic recall" and keep lexical search.
"""
from __future__ import annotations

import math
from typing import Any

import httpx

from app.llm.providers import auth_headers, normalize_base_url

MAX_BATCH = 32
MAX_INPUT_CHARS = 1200


def embedding_model(settings: dict[str, Any]) -> str:
    return str((settings or {}).get("embedding_model", "") or "").strip()


def embed_texts(settings: dict[str, Any], texts: list[str], *, timeout: float = 15.0) -> list[list[float]]:
    """Embed ``texts`` (≤ 32 per request); returns L2-normalised vectors in order."""
    model = embedding_model(settings)
    base = normalize_base_url(str(settings.get("base_url", "")))
    if not model or not base:
        raise ValueError("未配置语义检索模型")
    vectors: list[list[float]] = []
    with httpx.Client(timeout=timeout) as client:
        for start in range(0, len(texts), MAX_BATCH):
            batch = [str(text or "")[:MAX_INPUT_CHARS] or " " for text in texts[start:start + MAX_BATCH]]
            response = client.post(
                f"{base}/embeddings",
                json={"model": model, "input": batch},
                headers=auth_headers(settings),
            )
            response.raise_for_status()
            data = sorted(response.json().get("data", []), key=lambda item: int(item.get("index", 0)))
            if len(data) != len(batch):
                raise ValueError("向量服务返回的条数与请求不一致")
            vectors.extend(normalize(item.get("embedding", [])) for item in data)
    return vectors


def normalize(vector: Any) -> list[float]:
    values = [float(value) for value in vector or []]
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]
