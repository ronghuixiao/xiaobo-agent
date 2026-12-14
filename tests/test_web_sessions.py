"""Check concurrent writes with one owner's shared long-term memory."""
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest

from src.api import chat
from src.companion.handler import ConversationHandler
from src.llm.base import ChatResponse
from src.utils import task_detector


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_overlapping_web_turns(test_settings, memory_db, monkeypatch, stream):
    llm = AsyncMock()
    llm.embed.return_value = [1.0, 0.0]
    handler = ConversationHandler(test_settings, llm, memory_db)
    background_id = handler.start_session()
    handler.extractor.extract = AsyncMock(return_value=([], None, [], False, {}))
    monkeypatch.setattr(chat, "_handler", handler)
    monkeypatch.setattr(chat, "_memory", memory_db)
    monkeypatch.setattr(chat, "_detect_task_list", None)
    monkeypatch.setattr(task_detector, "detect_task_completion_sync", Mock())
    endpoints = {r.path: r.endpoint for r in chat.create_chat_router().routes}
    from fastapi import FastAPI
    http = chat.Request({"type": "http", "app": FastAPI()})
    started, resume = asyncio.Event(), asyncio.Event()

    async def generate(messages, **kwargs):
        question = messages[-1].content
        if question == "A":
            started.set()
            await asyncio.wait_for(resume.wait(), timeout=5)
        return ChatResponse(content="reply-" + question)

    async def chunks(messages, **kwargs):
        yield (await generate(messages)).content

    handler.llm_resilient.chat = generate
    handler.llm_resilient.stream_chat = chunks

    async def ask(key):
        request = chat.ChatRequest(message=key, session_id="web-" + key)
        if stream:
            response = await endpoints["/api/chat/stream"](request, http)
            events = [json.loads(chunk[6:]) async for chunk in response.body_iterator]
            return events[0]["session_id"]
        return (await endpoints["/api/chat"](request, http)).session_id

    first = asyncio.create_task(ask("A"))
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        assert await ask("B") == "web-B"
    finally:
        resume.set()
        first_id = await first
    assert first_id == "web-A"
    history = endpoints["/api/chat/history"]
    assert await history(http) == {"messages": []}
    for key in ("A", "B"):
        rows = await memory_db.get_messages(session_id="web-" + key)
        assert sorted(m.content for m in rows) == [key, "reply-" + key]
        response = await history(http, session_id="web-" + key)
        assert sorted(m["content"] for m in response["messages"]) == [key, "reply-" + key]
    assert "reply-B" not in await handler._get_recent_context("web-A")
    assert handler._current_session_id == background_id
