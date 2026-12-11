"""Build and atomically replace the SQLite index read by FilesExplorer."""

from __future__ import annotations

import ast
import hashlib
import os
import re
import sqlite3
from pathlib import Path, PurePosixPath
from typing import Any

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)(api[_-]?key|secret|password)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
]
IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
}
SECRET_DIRS = {".ssh", ".aws", ".azure", ".kube", ".gnupg"}
TEXT_SUFFIXES = {
    ".py", ".pyi", ".js", ".ts", ".jsx", ".tsx", ".mjs",
    ".json", ".toml", ".yaml", ".yml", ".md", ".txt", ".rst",
    ".ini", ".cfg", ".conf", ".sh", ".sql", ".html", ".css",
}
TEXT_NAMES = {"readme", "license", "dockerfile", "makefile", ".gitignore"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path           TEXT PRIMARY KEY,
    sha256         TEXT,
    size_bytes     INTEGER NOT NULL DEFAULT 0,
    line_count     INTEGER NOT NULL DEFAULT 0,
    is_redacted    INTEGER NOT NULL DEFAULT 0 CHECK (is_redacted IN (0,1)),
    content        TEXT,
    content_status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS symbols (
    file_path  TEXT NOT NULL,
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL,
    line_no    INTEGER NOT NULL,
    body       TEXT,
    UNIQUE(file_path, kind, name, line_no)
);
CREATE TABLE IF NOT EXISTS imports (
    file_path  TEXT NOT NULL,
    module     TEXT NOT NULL,
    line_no    INTEGER NOT NULL,
    UNIQUE(file_path, module, line_no)
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_imports_module ON imports(module);
"""


class _Indexer(ast.NodeVisitor):
    def __init__(self, file_path: str, source: str, conn: sqlite3.Connection) -> None:
        self._path = file_path
        self._source = source
        self._conn = conn

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        body = ast.get_source_segment(self._source, node)
        self._conn.execute(
            "INSERT OR REPLACE INTO symbols VALUES (?,?,?,?,?)",
            (self._path, "function", node.name, node.lineno, body),
        )
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        body = ast.get_source_segment(self._source, node)
        self._conn.execute(
            "INSERT OR REPLACE INTO symbols VALUES (?,?,?,?,?)",
            (self._path, "class", node.name, node.lineno, body),
        )
        self.generic_visit(node)

    def visit_TypeAlias(self, node: ast.TypeAlias) -> None:
        name = node.name.id if isinstance(node.name, ast.Name) else None
        if name:
            self._conn.execute(
                "INSERT OR REPLACE INTO symbols VALUES (?,?,?,?,?)",
                (self._path, "type_alias", name, node.lineno, None),
            )

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._conn.execute(
                "INSERT OR REPLACE INTO imports VALUES (?,?,?)",
                (self._path, alias.name, node.lineno),
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            self._conn.execute(
                "INSERT OR REPLACE INTO imports VALUES (?,?,?)",
                (self._path, node.module, node.lineno),
            )



def _build_snapshot(
    conn: sqlite3.Connection,
    root: Path,
    checkpoint: Any,
    forbidden: set[str],
    skip_dirs: set[str],
    max_file_bytes: int,
) -> None:
    """Populate a fresh index without ever mutating the source repository."""
    conn.executescript(_SCHEMA)
    for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
        cur = Path(current)
        dirs[:] = sorted(
            d for d in dirs
            if d.casefold() not in skip_dirs and not (cur / d).is_symlink()
        )
        for name in sorted(files):
            fp = cur / name
            if fp.is_symlink() or not fp.is_file():
                continue
            rel = fp.relative_to(root).as_posix()
            data = fp.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            checkpoint.update(b"FILE\x00" + rel.encode() + b"\x00" + bytes.fromhex(digest))
            p = PurePosixPath(rel)
            n_lower = p.name.casefold()
            parts_lower = {part.casefold() for part in p.parts}
            if n_lower.startswith(".env") or n_lower in forbidden or parts_lower & SECRET_DIRS:
                conn.execute(
                    "INSERT INTO files VALUES (?,NULL,?,0,1,NULL,'path_redacted')",
                    (rel, len(data)),
                )
                continue
            if len(data) > max_file_bytes:
                conn.execute(
                    "INSERT INTO files VALUES (?,?,?,0,0,NULL,'too_large')",
                    (rel, digest, len(data)),
                )
                continue
            suffix = p.suffix.casefold()
            if suffix not in TEXT_SUFFIXES and n_lower not in TEXT_NAMES:
                conn.execute(
                    "INSERT INTO files VALUES (?,?,?,0,0,NULL,'non_text')",
                    (rel, digest, len(data)),
                )
                continue
            if b"\x00" in data:
                conn.execute(
                    "INSERT INTO files VALUES (?,?,?,0,0,NULL,'binary')",
                    (rel, digest, len(data)),
                )
                continue
            try:
                text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                conn.execute(
                    "INSERT INTO files VALUES (?,?,?,0,0,NULL,'non_utf8')",
                    (rel, digest, len(data)),
                )
                continue
            if any(pattern.search(text) for pattern in SECRET_PATTERNS):
                conn.execute(
                    "INSERT INTO files VALUES (?,?,?,?,0,NULL,'content_secret_pattern')",
                    (rel, digest, len(data), len(text.splitlines())),
                )
                continue

            conn.execute(
                "INSERT INTO files VALUES (?,?,?,?,0,?,'available')",
                (rel, digest, len(data), len(text.splitlines()), text),
            )
            if suffix == ".py":
                try:
                    _Indexer(rel, text, conn).visit(ast.parse(text, filename=rel))
                except SyntaxError:
                    conn.execute(
                        "UPDATE files SET content_status='syntax_error' WHERE path=?",
                        (rel,),
                    )

    # Explicit checkpoint tables are versioned with each complete snapshot.
    conn.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute(
        "INSERT INTO metadata VALUES ('checkpoint', ?)", (checkpoint.hexdigest(),),
    )
    conn.execute(
        "INSERT INTO metadata VALUES ('format_version', '1')",
    )


def build(
    repo_root: Path,
    db_path: Path,
    *,
    forbidden_names: list[str] | None = None,
    max_file_bytes: int = 200_000,
) -> str:
    """Build a fresh index snapshot and atomically replace db_path on success.

    A rebuild never removes source files and cannot leave stale metadata from a
    previous snapshot. If construction fails, the previous index is preserved.
    """
    if max_file_bytes < 1:
        raise ValueError("max_file_bytes must be positive")
    root = Path(repo_root).resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    destination = Path(db_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    checkpoint = hashlib.sha256()
    forbidden = {name.casefold() for name in (forbidden_names or [])}
    skip_dirs = {name.casefold() for name in IGNORED_DIRS | SECRET_DIRS}
    if temporary.exists():
        raise FileExistsError(f"stale index build in progress: {temporary}")
    conn = sqlite3.connect(temporary)
    try:
        _build_snapshot(conn, root, checkpoint, forbidden, skip_dirs, max_file_bytes)
        conn.commit()
    except BaseException:
        conn.close()
        temporary.unlink(missing_ok=True)
        raise
    else:
        conn.close()
    # os.replace does not change the repository, only this completed index snapshot.
    os.replace(temporary, destination)
    return checkpoint.hexdigest()

