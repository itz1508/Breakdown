"""Test-environment bootstrap loaded by pytest before its command-line options.

The workspace can have a restricted system TEMP. Recreate the configured local
base temp on every invocation because pytest removes it during startup.
"""

from pathlib import Path

import pytest


def pytest_configure(config: pytest.Config) -> None:
    base_temp = config.option.basetemp
    if base_temp:
        Path(base_temp).resolve().mkdir(parents=True, exist_ok=True)
