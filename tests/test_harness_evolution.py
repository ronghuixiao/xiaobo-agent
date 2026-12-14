import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from src.companion.evolution import policy_for
from src.companion.handler import ConversationHandler
from src.companion.harness import AgentHarness
from src.llm.base import ChatResponse
from src.tools.builtin import build_registry


def call(tool="query_tasks", **args):
    return json.dumps({"tool": tool, "args": args})


def model(*outputs):
    llm = AsyncMock()
    llm.chat.side_effect = [ChatResponse(content=o) for o in outputs]
    items = iter(outputs)

    async def stream(*args, **kwargs):
        for char in next(items):
            yield char

    llm.stream_chat = stream
    return llm


@pytest.mark.parametrize("stream", [False, True])
async def test_two_observations_saved_without_arguments(test_settings, memory_db, stream):
    await memory_db.save_task("园艺课", "2028-05-01")
    llm = AsyncMock()
    llm.embed.return_value = [1, 0]
    handler = ConversationHandler(test_settings, llm, memory_db, build_registry(memory_db))
    handler.llm_resilient = model(call(day="2028-05-01"), call("calculate", expression="7+5"), "园艺课，12。")
    handler.extractor.extract = AsyncMock(return_value=([], None, [], False, {}))
    question = "查下那天的安排，顺便算 7+5"
    if stream:
        answer = "".join([s async for s in handler.stream_handle_message(question)])
    else:
        answer = await handler.handle_message(question)
    assert answer == "园艺课，12。"
    trace = await handler.handle_message("/轨迹")
    assert "query_tasks" in trace and "calculate" in trace and "3 轮" in trace
    assert "7+5" not in trace and "园艺" not in trace
    assert len(await memory_db.get_messages()) == 2


@pytest.mark.parametrize("outputs,reason,count", [
    ([call(), call(status="pending", day="today")], "duplicate", 1),
    ([call(day="today"), call(day="tomorrow")], "budget", 1),
    ([call("query_tasks", day="invalid")], "tool_error", 1),
    ([call("calculate", expression="2**300")], "tool_error", 1),
    ([call(user_id="x")], "invalid", 0),
    ([call("not_allowed")], "invalid", 0),
    ([call() + call()], "invalid", 0),
    (["示例 " + call()], "answer", 0),
])
async def test_stops(memory_db, outputs, reason, count):
    h = AgentHarness(model(*outputs), build_registry(memory_db), max_calls=1)
    assert [out async for out in h.run([], 0)]
    assert h.trace["stop"] == reason and len(h.trace["steps"]) == count


@pytest.mark.parametrize("target", ["model", "tool"])
async def test_deadline(memory_db, target):
    async def wait(*args, **kwargs):
        await asyncio.sleep(10)

    registry = build_registry(memory_db)
    llm = model(call())
    if target == "model":
        llm.chat.side_effect = wait
    else:
        registry.execute = wait
    h = AgentHarness(llm, registry, model_seconds=.05, tool_seconds=.01)
    assert "超时" in "".join([out async for out in h.run([], 0)])
    assert h.trace["stop"] == target + "_timeout"


async def test_feedback_replay_and_rollback(memory_db, test_settings):
    handler = ConversationHandler(test_settings, AsyncMock(), memory_db)
    handler.llm_resilient = model("a", "b", "c", "d", "e")
    handler._get_related_memories = AsyncMock(return_value="旧记录")
    handler.extractor.extract = AsyncMock(return_value=([], None, [], False, {}))

    async def send(text):
        return await handler.handle_message(text, session_id="one")

    assert "等小柏" in await send("/反馈 太长")
    await send("一")
    assert "观察中" in await send("/反馈 少翻旧账")
    assert "重复" in await send("/反馈 少翻旧账")
    await send("二")
    reply = "".join([s async for s in handler.stream_handle_message("/反馈 少翻旧账", session_id="one")])
    assert "已生效" in reply
    assert not (await policy_for(memory_db, "two")).active
    await memory_db.close()
    await memory_db.initialize()
    await send("今天天气好")
    assert handler._get_related_memories.await_count == 2
    assert "已按偏好省略" in handler.llm_resilient.chat.await_args.args[0][0].content
    await send("之前说过什么")
    assert handler._get_related_memories.await_count == 3
    assert "观察中" in await send("/撤回反馈")
    await send("今天天气好")
    assert handler._get_related_memories.await_count == 4
    assert len(await memory_db.get_messages()) == 10
    assert handler.extractor.extract.await_count == 5


async def test_automatic_correction_expires_on_tool_success(memory_db, test_settings):
    handler = ConversationHandler(test_settings, AsyncMock(), memory_db, build_registry(memory_db), lite=True)
    handler.llm_resilient = model(call("bad"), call("bad"), call(), "没有安排", "好的")
    handler.extractor.extract = AsyncMock(return_value=([], None, [], False, {}))
    for i in range(2):
        await handler.handle_message("查看任务")
    assert "临时工具纠偏" in await handler.handle_message("/进化")
    assert await handler.handle_message("再查一次") == "没有安排"
    assert handler.llm_resilient.chat.await_args.kwargs["temperature"] == 0.2
    assert "临时工具纠偏" not in await handler.handle_message("/进化")
    await handler.handle_message("谢谢")
    assert handler.llm_resilient.chat.await_args.kwargs["temperature"] == 0.7


@pytest.mark.parametrize("text,expected", [
    ("帮我算一下 36÷6", "6"), ("计算 1/4", "0.25"),
    ("2026-12-15", None), ("别算 3+4", None), ("我喜欢星期五", None),
])
async def test_direct_tool_routing(memory_db, text, expected):
    h = AgentHarness(None, build_registry(memory_db))
    assert await h.explicit(text) == expected
    assert h.trace["model_rounds"] == 0
    assert len(h.trace["steps"]) == int(expected is not None)
