import pytest
from tests.eval.tool_routing import CASES, score


def test_scores_defaults_errors_and_missing_predictions():
    result = score([
        {"id": "t01", "tool": "query_tasks", "args": {"day": "today"}},
        {"id": "t02", "tool": "query_tasks", "args": {}},
        {"id": "n01", "tool": "query_tasks", "args": {}},
        {"id": "a01", "tool": "clarify", "args": {}},
    ])
    assert result["route_hits"] == 3 and result["exact_hits"] == 2
    assert result["false_calls"] == 1 and result["no_call_cases"] == 9
    assert result["missing"] == len(CASES) - 4
    assert set(result["misses"]) >= {"t02", "n01"}


@pytest.mark.parametrize("keys", [["t01", "t01"], ["unknown"]])
def test_inconsistent_dataset(keys):
    with pytest.raises(ValueError):
        score([{"id": key} for key in keys])
