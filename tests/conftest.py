"""Test isolation: the suite must never touch the author's real ``data/`` directory.

Every runtime path (database, secrets, telemetry, settings file, evaluations,
backups) is pointed at a throw-away directory *before* any ``app`` module is
imported, and a session guard fails fast if a path still resolves into the
repository's ``data/`` folder (on an author's machine that folder holds the
real manuscript database and its rotating backups).
"""
import os
import tempfile
from pathlib import Path

import pytest

_runtime = tempfile.TemporaryDirectory(prefix="inkforge-tests-")
_RUNTIME_ROOT = Path(_runtime.name)
os.environ["INKFORGE_DB_PATH"] = str(_RUNTIME_ROOT / "test.db")
# Look-up tool calls before writing would reach real endpoints; tests opt in.
os.environ["INKFORGE_LOOKBACK"] = "off"
os.environ["INKFORGE_SECRET_PATH"] = str(_RUNTIME_ROOT / "test-secrets.db")
os.environ["INKFORGE_BACKUP_PATH"] = str(_RUNTIME_ROOT / "backups")

REPO_DATA = (Path(__file__).resolve().parents[1] / "data").resolve()


def _inside_repo_data(path: Path) -> bool:
    try:
        Path(path).resolve().relative_to(REPO_DATA)
    except ValueError:
        return False
    return True


@pytest.fixture(autouse=True, scope="session")
def _guard_real_data_directory():
    from app.core.config import settings

    for name in ("database_path", "secret_path", "telemetry_path", "backup_path"):
        path = getattr(settings, name)
        assert not _inside_repo_data(path), f"{name} points into the real data/ directory: {path}"
    yield


@pytest.fixture(autouse=True)
def _no_scope_left_behind():
    """Looking up a chapter outside a request says for whom the next calls are counted, and that would hold for every later test."""
    from app.llm import telemetry

    before = telemetry.current_scope()
    yield
    telemetry.bind_scope(*before)


@pytest.fixture(autouse=True)
def _no_reading_beside_the_steps(monkeypatch):
    """Every run of the director asks a real endpoint for the table of measures and reads cards and volumes over once more.

    Tests about these steps set their own.
    """
    from app.api import container

    async def no_table(_project):
        return None, []

    async def no_affair(_project):
        return {}, []

    async def no_cards(_project, _bible):
        return {}, []

    async def same_voices(project, _free):
        return project["characters"], []

    async def same_lead(project, _index):
        return project["characters"], []

    async def nothing_to_look_up(project, _index, _instruction=""):
        from app.planning.real_world import LookedUp

        return LookedUp(project["research"], [], [])

    async def same_volumes(_project, _bible, volumes, _fresh=()):
        return volumes, []

    async def no_questions(_project, bible, volumes):
        return bible, volumes, []

    async def no_listener(_project, items, _reading, _completion, _first=()):
        return items, []

    monkeypatch.setattr(container, "director_scales", no_table)
    monkeypatch.setattr(container, "director_affair", no_affair)
    monkeypatch.setattr(container, "director_card_answers", no_cards)
    monkeypatch.setattr(container, "director_voices", same_voices)
    monkeypatch.setattr(container, "director_old_days", same_lead)
    monkeypatch.setattr(container, "director_real_facts", nothing_to_look_up)
    monkeypatch.setattr(container, "director_agree_volumes", same_volumes)
    monkeypatch.setattr(container, "director_question_plan", no_questions)
    monkeypatch.setattr("app.planning.beats.question_chapters", no_listener)
    monkeypatch.setattr("app.planning.beats.cut_back", no_listener)
    yield


@pytest.fixture(autouse=True)
def _guard_backup_location(monkeypatch):
    """Backups may be relocated at runtime (settings file); keep them out of data/."""
    from app.api import container

    location = getattr(container, "backup_location", None)
    path = getattr(location, "path", None)
    if path is not None:
        assert not _inside_repo_data(path), f"backup location points into data/: {path}"
    yield
