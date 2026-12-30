from __future__ import annotations

import sqlite3

from app.storage.project_store import CLEAR_ALL_KEYS, MODEL_SETTINGS, ProjectStore
from app.storage.secret_store import SHARED_SCOPE

A, B = "https://api.a.example/v1", "https://api.b.example/v1"


def _store(tmp_path):
    return ProjectStore(tmp_path / "books.db", tmp_path / "keys.db")


def _set(store, book_id, base, key, reason=MODEL_SETTINGS, model="m"):
    book = store.get(book_id)
    book["settings"].update(base_url=base, api_key=key, model=model)
    return store.save(book_id, book, reason=reason)


def _key(store, book_id):
    return store.get(book_id)["settings"]["api_key"]


def _books(store, count=2):
    return [store.create(f"书{n}")["id"] for n in range(count)]


def test_a_saved_key_serves_other_books_new_books_and_outlives_its_book(tmp_path):
    store = _store(tmp_path)
    first, second = _books(store)
    _set(store, second, A, "", reason="autosave")
    _set(store, first, A + "/", "key-one-marker")
    assert _key(store, second) == "key-one-marker"
    store.delete(first)
    fresh = store.get(store.create("新书")["id"])["settings"]
    assert (fresh["base_url"], fresh["model"], fresh["api_key"]) == (A, "m", "key-one-marker")
    for name in ("books.db", "keys.db"):
        assert b"key-one-marker" not in (tmp_path / name).read_bytes()


def test_a_key_never_goes_to_another_address(tmp_path):
    store = _store(tmp_path)
    first, second = _books(store)
    _set(store, first, A, "key-a")
    _set(store, second, B, "", reason="autosave")
    assert not _key(store, second)
    _set(store, second, B, "key-b")
    assert (_key(store, first), _key(store, second)) == ("key-a", "key-b")
    # Moving to a known address with the old key still in the field takes that address's own key.
    assert _set(store, first, B, "key-a")["settings"]["api_key"] == "key-b"


def test_a_new_key_replaces_the_old_one_and_an_ordinary_save_does_not_bring_it_back(tmp_path):
    store = _store(tmp_path)
    first, second = _books(store)
    _set(store, first, A, "old")
    stale = store.get(second)
    _set(store, first, A, "new")
    stale["title"] = "改名"
    assert store.save(second, stale)["settings"]["api_key"] == "new"
    assert _key(store, first) == "new"


def test_clearing_holds_for_all_books(tmp_path):
    store = _store(tmp_path)
    first, second, third = _books(store, 3)
    _set(store, first, A, "key-a")
    _set(store, second, A, "key-a")
    _set(store, third, B, "key-b")
    _set(store, first, A, "")
    assert (_key(store, first), _key(store, second), _key(store, third)) == ("", "", "key-b")
    _set(store, first, A, "", reason=CLEAR_ALL_KEYS)
    assert not _key(store, third)
    assert not any(_key(_store(tmp_path), book) for book in (first, second, third))


def test_keys_older_versions_kept_with_one_book_are_shared_once(tmp_path):
    store = _store(tmp_path)
    first, second = _books(store)
    for book in (first, second):
        _set(store, book, A, "", reason="autosave")
    with sqlite3.connect(tmp_path / "keys.db") as db:
        db.execute("DELETE FROM project_secrets WHERE project_id = ?", (SHARED_SCOPE,))
    store.secret_store.replace(first, {"settings.api_key": "kept"})
    assert not _key(store, second)
    assert _key(_store(tmp_path), second) == "kept"


def test_an_unreadable_shared_key_does_not_lock_the_books(tmp_path):
    store = _store(tmp_path)
    first, second = _books(store)
    _set(store, second, B, "", reason="autosave")
    _set(store, first, A, "key-a")
    with sqlite3.connect(tmp_path / "keys.db") as db:
        db.execute("UPDATE project_secrets SET value = substr(value, 1, length(value) - 8) || 'AAAAAAA='")
    assert _store(tmp_path).get(second)["settings"]["base_url"] == B
