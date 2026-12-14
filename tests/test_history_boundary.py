"""Test history retrieval through both chat paths, with no external services."""

from unittest.mock import AsyncMock

import pytest

from src.companion.handler import ConversationHandler
from src.llm.base import ChatResponse
from src.memory.base import ConversationMessage
from src.memory.embedding_cache import EmbeddingCache


async def ask(handler, text, stream=False):
    prompts = []

    async def chat(messages, **kwargs):
        prompts.append(messages[0].content)
        return ChatResponse(content="ok")

    async def stream_chat(messages, **kwargs):
        prompts.append(messages[0].content)
        yield "ok"

    handler.llm_resilient.chat = chat
    handler.llm_resilient.stream_chat = stream_chat
    handler.extractor.extract = AsyncMock(return_value=([], None, [], False, {}))
    if stream:
        assert [chunk async for chunk in handler.stream_handle_message(text)] == ["ok"]
    else:
        assert await handler.handle_message(text) == "ok"
    return prompts[0].split("## 相关历史记忆（语义检索）")[1].split("## 最近对话记录")[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_current_turn_is_not_history(test_settings, memory_db, stream):
    llm = AsyncMock()
    llm.embed.return_value = [1.0, 0.0]
    handler = ConversationHandler(test_settings, llm, memory_db)
    text = "我最后定了几点取面包？"
    history = await ask(handler, text, stream)
    assert "暂无相关记忆" in history
    handler.start_session()
    repeated = await ask(handler, text, stream)
    assert repeated.count(text) == 1


@pytest.mark.asyncio
async def test_existing_history_is_preserved(test_settings, memory_db):
    previous = "改到上午十点取面包。"
    await memory_db.save_message(ConversationMessage(
        session_id="previous", role="user", content=previous
    ))
    llm = AsyncMock()
    llm.embed.return_value = [1.0, 0.0]
    handler = ConversationHandler(test_settings, llm, memory_db)
    question = "我最后定了几点取面包？"
    history = await ask(handler, question)
    assert previous in history
    assert question not in history


@pytest.mark.asyncio
async def test_new_message_is_indexed_after_warmup(test_settings, memory_db):
    llm = AsyncMock()
    llm.embed.return_value = [1.0, 0.0]
    handler = ConversationHandler(test_settings, llm, memory_db)
    await ask(handler, "上午准备看书")
    await ask(handler, "改成七点出门")
    saved = await memory_db.get_messages()
    cache = EmbeddingCache(llm, memory_db)
    cached = await cache.get_all_by_type("message")
    assert {key for key, _ in cached} == {m.id for m in saved if m.role == "user"}
    assert llm.embed.await_count == 2


@pytest.mark.asyncio
async def test_different_endings_use_distinct_query_vectors(test_settings, memory_db):
    llm = AsyncMock()
    llm.embed.side_effect = [[1.0, 0.0], [0.0, 1.0]]
    handler = ConversationHandler(test_settings, llm, memory_db)
    prefix = "请根据之前的对话，帮我回忆一下我的计划。" * 3
    for suffix in ["烘焙", "骑行", "烘焙"]:
        await handler._get_related_memories(prefix + suffix)
    assert [call.args[0] for call in llm.embed.await_args_list] == [
        prefix + "烘焙", prefix + "骑行"
    ]
