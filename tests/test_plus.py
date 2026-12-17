import io
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock
from src import lite
from src.companion.growth import trigger, execute
from src.companion.study_plus import outcomes
from src.companion.handler import ConversationHandler
from src.memory.managed import ManagedMemory
from datetime import date, timedelta


@pytest.mark.parametrize(
    "msg,result",
    [
        ("今天接雨水看了题解才写出来", ("作答", "接雨水=提示")),
        ("今天接雨水看了题解还是没写出来", ("作答", "接雨水=遗忘")),
        ("今天快排自己做出来了", ("作答", "快排=独立")),
        ("我今天没时间做接雨水", ("作答", "接雨水=没时间")),
        ("今天复习什么？", ("复习计划", "")),
        ("面试问了快排、Redis，快排没写出来", ("面试复盘", "Redis；快排=遗忘")),
        ("查一下资料里的快排", ("查笔记", "快排")),
        ("明天接雨水看了题解才写出来", None),
        ("如果快排没做出来", None),
        ("不要记录快排没做出来", None),
        ("我室友快排做错了", None),
        ("快排独立做完了吗", None),
        ("昨天快排独立做完了", None),
        ("快排看了题解才写出来怎么办", None),
    ],
)
def test_trigger(msg, result):
    assert trigger(msg) == result


@pytest.mark.asyncio
async def test_outcomes(memory_db):
    mem = ManagedMemory(memory_db)
    await mem.start()
    day = date(2026, 1, 1)
    await execute(mem, "作答", "快排=提示", day)
    assert "不足" in await outcomes(memory_db._db)
    await execute(mem, "策略", "v2", day)
    await execute(mem, "作答", "快排=没时间", day + timedelta(days=1))
    await execute(mem, "作答", "快排=遗忘", day + timedelta(days=2))
    await execute(mem, "作答", "快排=独立", day + timedelta(days=2))
    s = await outcomes(memory_db._db)
    assert "独立完成 1/1" in s and "2.0 天" in s and "v1" in s and "v2" not in s


def pdf():
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DecodedStreamObject, DictionaryObject

    w = PdfWriter()
    page = w.add_blank_page(width=200, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 120 Td (Redis ZSET) Tj ET")
    page[NameObject("/Contents")] = stream
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_upload(tmp_path, monkeypatch):
    monkeypatch.setenv("XIAOBO_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(lite, "create_llm_provider", lambda _: AsyncMock())
    with TestClient(lite.app, base_url="http://127.0.0.1") as c:

        def ask(s):
            return c.post(
                "/api/chat", json={"message": s, "session_id": "demo"}
            ).json()["reply"]

        def send(name, data):
            return c.post(
                "/api/chat/document",
                params=dict(name=name),
                content=data,
                headers={"content-type": "application/octet-stream"},
            )

        assert send("a.pdf", pdf()).status_code == 200
        assert "第1页" in ask("/查资料 Redis")
        assert send("a.pdf", b"invalid").status_code == 422
        assert send("../foo.md", b"bad").status_code == 422
        assert send("算法.md", "# 分治\n快排分区".encode()).status_code == 200
        result = ask("查一下资料里的快排")
        assert "算法.md · 分治" in result
        assert "分治" in ConversationHandler._sources(result)
        assert "删除" in ask("/删资料 算法.md")
        assert "算法.md" not in ask("/资料")
        assert "提示" in ask("今天接雨水看了题解才写出来")
        assert "接雨水" in ask("/学习进度")
