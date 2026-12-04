from __future__ import annotations

import json

import pytest

from breakdown.shared.base import RoleOperationError
from breakdown.shared.model_loop import render_json


def test_render_json_preserves_complete_value() -> None:
    rendered = render_json({"answer": 42})
    assert json.loads(rendered) == {"answer": 42}


def test_render_json_rejects_oversized_value_instead_of_truncating() -> None:
    with pytest.raises(RoleOperationError, match="instead of truncating"):
        render_json({"value": "x" * 100}, limit=20)


def test_render_json_rejects_non_positive_limit() -> None:
    with pytest.raises(ValueError, match="must be positive"):
        render_json({"answer": 42}, limit=0)
