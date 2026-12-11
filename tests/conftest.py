from __future__ import annotations

from pathlib import Path

import pytest

from discovery.index import build


@pytest.fixture
def repo_db(tmp_path: Path) -> str:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "src").mkdir()
    (repo / "src" / "main.py").write_text(
        "import os\nimport json\n\ndef hello():\n    return 1\n\nclass MyClass:\n    pass\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("readme\nsecond line\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        "[project]\nname = 'fixture-project'\nversion = '1.0.0'\n", encoding="utf-8",
    )
    (repo / ".env").write_text("API_KEY=do_not_expose", encoding="utf-8")
    db = tmp_path / "index.db"
    build(repo, db)
    return str(db)


@pytest.fixture
def memory_db(tmp_path: Path):
    from system.memory import MemoryStore

    store = MemoryStore(tmp_path / "memory.db", max_content_bytes=1_000, max_memories=3)
    store.create("project", "Project", "Derived project notes")
    return store
