"""Reproducible cross-platform development environment setup.

Usage: python scripts/setup_dev.py [--python PYTHON] [--venv PATH] [--skip-tests]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(python: str, *args: str, cwd: Path = ROOT) -> None:
    environment = os.environ.copy()
    temp = ROOT / ".test-tmp"
    temp.mkdir(exist_ok=True)
    environment["TMPDIR"] = str(temp)
    environment["TEMP"] = str(temp)
    environment["TMP"] = str(temp)
    subprocess.run([python, *args], cwd=cwd, env=environment, check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--venv", type=Path, default=ROOT / ".venv")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument(
        "--observability", action="store_true",
        help="Install optional MLflow/OpenAI tracing dependencies",
    )
    args = parser.parse_args()
    venv = args.venv.resolve()
    python = (
        venv / "Scripts" / "python.exe"
        if os.name == "nt"
        else venv / "bin" / "python"
    )
    if not python.exists():
        run(args.python, "-m", "venv", str(venv), cwd=Path.cwd())
    python = str(python)
    run(python, "-m", "pip", "install", "--upgrade", "pip", "setuptools")
    extras = "dev,observability" if args.observability else "dev"
    run(python, "-m", "pip", "install", "-e", f"{ROOT}[{extras}]")
    run(python, "-m", "pip", "check")
    if not args.skip_tests:
        run(python, "-m", "pytest", "-q")
        run(python, "-m", "ruff", "check", str(ROOT))
    print(f"Breakdown environment ready: {python}")


if __name__ == "__main__":
    main()
