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


@pytest.mark.asyncio
async def test_local_runner_no_answers_or_history_sent(tmp_path):
    from unittest.mock import AsyncMock
    from src.llm.base import ChatResponse
    from tests.eval.run_local_routing import evaluate

    llm = AsyncMock()
    llm.name = "mock"
    llm.chat.side_effect = [ChatResponse(content="not JSON")] + [
        ChatResponse(content='{"tool":"chat","args":{}}')
    ] * (len(CASES) - 1)
    path = tmp_path / "predictions.jsonl"
    report = await evaluate(llm, path)
    assert report["invalid"] == 1 and report["exact_hits"] == 5
    assert len(path.read_text(encoding="utf-8").splitlines()) == len(CASES)
    assert llm.chat.await_count == len(CASES)
    for call, case in zip(llm.chat.await_args_list, CASES):
        system, user = call.args[0]
        assert system.content == llm.chat.await_args_list[0].args[0][0].content
        assert user.content == case[1]
    with pytest.raises(FileExistsError):
        await evaluate(llm, path)
