from datetime import date, timedelta
from unittest.mock import AsyncMock
import pytest
from fastapi.testclient import TestClient
from src import lite
from src.memory.managed import ManagedMemory
from src.companion.growth import execute, replay, documents


def test_learning_api(tmp_path, monkeypatch):
    monkeypatch.setenv("XIAOBO_DB", str(tmp_path / "personal.db"))
    monkeypatch.setattr(lite, "create_llm_provider", lambda _: AsyncMock())
    with TestClient(lite.app, base_url="http://127.0.0.1") as c:

        def ask(text):
            return c.post(
                "/api/chat", json=dict(message=text, session_id="first")
            ).json()["reply"]

        assert "/回放" in ask("/学习")
        assert "用法" in ask("面试复盘：快排=独立；Redis=未知")
        assert "快排" not in ask("/学习进度")
        assert "未评价" in ask("面试复盘：快排=遗忘；网络")
        assert "网络" not in ask("/学习进度")
        for _ in range(2):
            assert "1/3" in ask("/作答 快排=独立")
        assert "作答" in ask("/轨迹")
        assert "v2" in ask("/策略 v2")
        assert "v1" in ask("/回滚")
        assert "v2" in ask("/回放")
        r = c.post(
            "/api/chat/stream",
            json=dict(message="/错题 接雨水=指针", session_id="second"),
        )
        assert "done" in r.text and "接雨水" in ask("/学习进度")
        assert "保存" in ask("/笔记 快排=先分区再递归")
        assert "递归" in ask("/查笔记 快排")
        ask("/删笔记 快排")
        assert "暂无" in ask("/查笔记 快排")


@pytest.mark.asyncio
async def test_journal(memory_db):
    mem = ManagedMemory(memory_db)
    await mem.start()
    d = date(2026, 1, 1)
    await execute(mem, "错题", "接雨水=移动错误", d)
    assert "接雨水" in await execute(mem, "复习计划", "", d + timedelta(days=1))
    for _ in range(2):
        assert "1 项" in await execute(mem, "加入计划", "", d + timedelta(days=1))
    assert (
        len(
            await memory_db.get_tasks_for_date(
                str(d + timedelta(days=1)), task_type="user"
            )
        )
        == 1
    )
    await execute(mem, "作答", "接雨水=没时间", d + timedelta(days=1))
    assert "接雨水" not in await execute(mem, "复习计划", "", d + timedelta(days=1))
    assert "接雨水" in await execute(mem, "复习计划", "", d + timedelta(days=2))
    assert "没时间" in (await documents(memory_db._db))["s:接雨水"]


def test_replay():
    d = date(2026, 1, 1)
    events = {d: {"a": "独立", "b": "遗忘", "c": "提示"}}
    before, plan, _ = replay(events, "v1", d + timedelta(days=1))
    assert plan == ["b"]
    assert replay(events, "v2", d)[0]["c"][0] > before["c"][0]
    assert "上限 1" in replay(events, "v1", d + timedelta(days=2))[2]


@pytest.mark.asyncio
async def test_study_in_retrieval(memory_db):
    from types import SimpleNamespace
    from src.companion.handler import ConversationHandler

    mem = memory_db.managed = ManagedMemory(memory_db)
    await mem.start()
    handler = SimpleNamespace(memory=memory_db, lite=True, embedding_llm=None)

    async def recall():
        return await ConversationHandler._get_related_memories(handler, "快排")

    await execute(mem, "笔记", "快排=先分区再递归", date.today())
    await execute(mem, "作答", "快排=提示", date.today())
    result = await recall()
    assert "先分区" in result and "提示" in result
    await execute(mem, "笔记", "快排=更新", date.today())
    assert "先分区" not in await recall()
    await execute(mem, "删笔记", "快排", date.today())
    assert "更新" not in await recall()
