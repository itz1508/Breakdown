"""Demo-adapter loading tests (multi-directory independent loading).

Synthetic demo directories only (app.py WITHOUT openai or runtime auth):
no LLM calls, no traces, no demo project import. Verifies: two
directories load INDEPENDENTLY in one process, the loader cache is
idempotent per directory, a missing app.py raises ValueError, and
sys.path is never mutated.

Run standalone:  python tests/unit/test_demo_adapter.py
main() returns the failure count (0 = all pass).
"""

import os
import tempfile
import sys

from system.guardrails.chat.adapters import demo  # noqa: E402


def _make_demo(base, name, kb):
    d = os.path.join(base, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "app.py"), "w") as fh:
        fh.write(f"KB = {kb!r}\nMODEL_ENDPOINT = 'test-endpoint-{name}'\n")
    return d


def test_two_directories_load_independently():
    base = tempfile.mkdtemp(prefix="cag_adapter_test_")
    d1 = _make_demo(base, "demoA", "A")
    d2 = _make_demo(base, "demoB", "B")
    m1 = demo.load_demo_app(d1)
    m2 = demo.load_demo_app(d2)
    assert m1 is not m2, "second directory must not reuse the first module"
    assert m1.KB == "A" and m2.KB == "B", (m1.KB, m2.KB)
    # same app.py CONTENT, different directories: still independent modules
    d3 = _make_demo(base, "demoC", "A")
    m3 = demo.load_demo_app(d3)
    assert m3 is not m1 and m3.KB == "A"
    pass
def test_cache_is_idempotent_per_directory():
    base = tempfile.mkdtemp(prefix="cag_adapter_test_")
    d1 = _make_demo(base, "demoA", "A")
    m1 = demo.load_demo_app(d1)
    assert demo.load_demo_app(d1) is m1
    # the env-var route resolves through the same per-directory cache
    old = os.environ.get(demo.DEMO_PROJECT_DIR_ENV)
    os.environ[demo.DEMO_PROJECT_DIR_ENV] = d1
    try:
        assert demo.load_demo_app() is m1
    finally:
        if old is None:
            del os.environ[demo.DEMO_PROJECT_DIR_ENV]
        else:
            os.environ[demo.DEMO_PROJECT_DIR_ENV] = old
    pass
def test_missing_app_py_raises_valueerror():
    base = tempfile.mkdtemp(prefix="cag_adapter_test_")
    try:
        demo.load_demo_app(base)
        raise AssertionError("no raise")
    except ValueError as e:
        assert "app.py" in str(e)
    pass
def test_sys_path_never_mutated():
    base = tempfile.mkdtemp(prefix="cag_adapter_test_")
    d1 = _make_demo(base, "demoA", "A")
    before = list(sys.path)
    demo.load_demo_app(d1)
    assert sys.path == before, "sys.path must not be touched"
    pass
# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------


def main():
    tests = [
        test_two_directories_load_independently,
        test_cache_is_idempotent_per_directory,
        test_missing_app_py_raises_valueerror,
        test_sys_path_never_mutated,
    ]
    failures = 0
    for t in tests:
        try:
            note = t()
            print(f"PASS  {t.__name__}: {note}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {t.__name__}: {e}")
        except Exception as e:
            failures += 1
            print(f"ERROR {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return failures


if __name__ == "__main__":
    sys.exit(main())
