"""Offline checks. The LLM is scripted, SQLite and the tool executor are real."""
from datetime import date
from unittest.mock import AsyncMock

import pytest

from src.companion.handler import ConversationHandler
from src.llm.base import ChatMessage, ChatResponse
from src.llm.resilience import ResponseCache
from src.tools.builtin import TaskQueryTool, build_registry


@pytest.mark.asyncio
async def test_user_tasks_only_and_read_only(memory_db):
    day = "2028-02-29"
    tool = TaskQueryTool(memory_db, today=lambda: date(2028, 2, 28))
    await memory_db.save_task("交报告", day, "10:00")
    await memory_db.save_task("买票", day, status="done")
    await memory_db.save_task("系统巡检", day, task_type="builtin")
    original = await memory_db.get_tasks_for_date(day)
    assert (await tool.execute()).data["total"] == 0
    pending = await tool.execute(day="tomorrow")
    assert pending.data["day"] == day
    assert pending.data["items"] == [{"title": "交报告", "time": "10:00", "status": "pending"}]
    assert (await tool.execute(day=day, status="all")).data["total"] == 2
    assert (await tool.execute(day=day, status="done")).data["items"][0]["title"] == "买票"
    assert await memory_db.get_tasks_for_date(day) == original


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {"day": "2027-02-29"}, {"day": None}, {"day": "20280228"}, {"status": "delete"},
    {"user_id": "somebody-else"}, {"session_id": "new"}, {"db_path": "other.db"},
])
async def test_invalid_arguments_never_read_db(args):
    memory = AsyncMock()
    assert not (await build_registry(memory).execute("query_tasks", args)).success
    memory.get_tasks_for_date.assert_not_awaited()


@pytest.mark.asyncio
async def test_result_size_and_private_fields():
    memory = AsyncMock()
    memory.get_tasks_for_date.return_value = [
        {"status": "pending", "title": "x" * 400, "id": "private", "time": ""}
    ] * 22
    result = await TaskQueryTool(memory).execute()
    assert result.data["truncated"] and result.data["total"] == 22
    assert len(result.data["items"]) == 20
    assert len(result.data["items"][0]["title"]) == 160
    assert "private" not in str(result.data)


def test_cache_includes_tool_result_suffix():
    cache = ResponseCache()
    first, second = [[ChatMessage(role="user", content="x" * 250 + status)]
                     for status in ("pending", "done")]
    cache.set(first, 0.3, "待办")
    assert cache.get(first, 0.3) == "待办"
    assert cache.get(second, 0.3) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["chat", "fenced", "raw", "plain"])
async def test_end_to_end_task_query(test_settings, memory_db, mode):
    registry = build_registry(memory_db)
    registry.register(TaskQueryTool(memory_db, today=lambda: date(2027, 12, 31)))
    await memory_db.save_task("寄明信片", "2028-01-01", "09:00")
    llm = AsyncMock()
    llm.embed.return_value = [1.0, 0.0]
    handler = ConversationHandler(test_settings, llm, memory_db, tool_registry=registry)
    handler.extractor.extract = AsyncMock(return_value=([], None, [], False, {}))
    first = '{ "tool": "query_tasks", "args": {"day":"tomorrow"} }'
    expected = "明天九点寄明信片。"
    if mode == "fenced":
        first = "```json\n" + first + "\n```"
    if mode == "plain":
        first = expected = "普通文字 `a` 和 {例子}。"
    prompts = []

    def reply(messages):
        prompts.append(messages[-1].content)
        assert "query_tasks" in messages[0].content
        if len(prompts) == 1:
            return first
        assert "寄明信片" in prompts[-1] and "2028-01-01" in prompts[-1]
        return expected

    async def chat(messages, **kwargs):
        return ChatResponse(content=reply(messages))

    async def stream(messages, **kwargs):
        for char in reply(messages):
            yield char

    handler.llm_resilient.chat = chat
    handler.llm_resilient.stream_chat = stream
    question = "明天还有什么没做？"
    if mode == "chat":
        assert await handler.handle_message(question) == expected
    else:
        assert "".join([s async for s in handler.stream_handle_message(question)]) == expected
    assert len(prompts) == (1 if mode == "plain" else 2)
    assert [m.content for m in await memory_db.get_messages() if m.role == "assistant"] == [expected]
