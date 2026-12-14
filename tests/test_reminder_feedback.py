from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.companion.reminders import notify_due_tasks


@pytest.mark.asyncio
async def test_reminder_does_not_complete_a_task(memory_db):
    now = datetime(2028, 5, 1, 7, 0)
    day = now.date().isoformat()
    await memory_db.create_task("取面包", day, "07:00")
    tasks = await memory_db.get_tasks_for_date(day)
    send = AsyncMock(side_effect=[False, True, True])
    sent = {}
    await notify_due_tasks(tasks, now - timedelta(minutes=1), send, sent, memory_db)
    send.assert_not_awaited()
    await notify_due_tasks(tasks, now, send, sent, memory_db)
    assert not sent and not await memory_db.get_messages()
    for minute in [1, 2]:
        await notify_due_tasks(tasks, now + timedelta(minutes=minute), send, sent, memory_db)
    assert send.await_count == 2
    assert len(await memory_db.get_messages()) == 1
    assert (await memory_db.get_tasks_for_date(day))[0]["status"] == "pending"
    tasks[0]["time"] = "07:12"
    await notify_due_tasks(tasks, now + timedelta(minutes=12), send, sent, memory_db)
    assert send.await_count == 3


@pytest.mark.asyncio
async def test_skip_invalid_done_and_expired_tasks():
    now = datetime(2028, 5, 1, 7, 0)
    tasks = [dict(id=i, date="2028-05-01", title="test", time=t, status=s)
             for i, (t, s) in enumerate([
                ("07:00", "done"), ("oops", "pending"), ("06:29", "pending"),
                ("", "pending"), ("07:00", "pending")
             ])]
    send = AsyncMock(return_value=True)
    await notify_due_tasks(tasks, now, send, {}, AsyncMock())
    send.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True, False])
async def test_web_only_uses_user_text(monkeypatch, stream):
    from src.api import chat
    from src.utils import task_detector

    handler = MagicMock()
    handler._current_session_id = "test"
    handler.handle_message = AsyncMock(return_value="事情已经做完了")

    async def chunks(text, *, session_id):
        assert session_id
        yield "事情已经做完了"

    handler.stream_handle_message = chunks
    detect = MagicMock()
    monkeypatch.setattr(chat, "_handler", handler)
    monkeypatch.setattr(chat, "_detect_task_list", None)
    monkeypatch.setattr(task_detector, "detect_task_completion_sync", detect)
    route = "/api/chat/stream" if stream else "/api/chat"
    endpoint = next(r.endpoint for r in chat.create_chat_router().routes if r.path == route)
    from fastapi import FastAPI
    http = chat.Request({"type": "http", "app": FastAPI()})
    response = await endpoint(chat.ChatRequest(message="我还没取"), http)
    if stream:
        assert len([chunk async for chunk in response.body_iterator]) == 3
    assert [c.args[0] for c in detect.call_args_list] == ["我还没取"]
