"""Import-isolation test for Breakdown's guard core.

The guard core must import and run with ``mlflow`` blocked, proving that
observability remains optional and that the stdlib-only guard core keeps a
clean dependency boundary.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]


def _blocked_import_code() -> str:
    return f"""
import sys
class _BlockMLflow:
    def find_spec(self, name, path=None, target=None):
        if name == "mlflow" or name.startswith("mlflow."):
            raise ModuleNotFoundError("mlflow is blocked for this test")
        return None
sys.meta_path.insert(0, _BlockMLflow())
sys.path.insert(0, {str(_ROOT)!r})
from system.guardrails import chat as gm
assert gm.__version__ == "0.2.0"
assert not any(m == "mlflow" or m.startswith("mlflow.") for m in sys.modules)
docs = [gm.RetrievedDocument(content="a")]
r = gm.guarded_answer("q", lambda q: docs, lambda q, d: "x [0]")
assert r.passed and r.action_taken == "pass_through"
print("CORE IMPORT OK")
"""


def test_guard_core_imports_without_mlflow():
    result = subprocess.run(
        [sys.executable, "-c", _blocked_import_code()],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (result.stdout + result.stderr)


def main():
    tests = [test_guard_core_imports_without_mlflow]
    failures = 0
    for test in tests:
        try:
            test()
            print(f"PASS  {test.__name__}")
        except AssertionError as exc:
            failures += 1
            print(f"FAIL  {test.__name__}: {exc}")
        except Exception as exc:
            failures += 1
            print(f"ERROR {test.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return failures


if __name__ == "__main__":
    raise SystemExit(main())
