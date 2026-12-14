import time


import pytest

from src.memory.base import ExtractedFact, ConversationMessage
from src.memory.managed import ManagedMemory


@pytest.mark.asyncio
async def test_governance(memory_db):
    mem = memory_db.managed = ManagedMemory(memory_db)
    await mem.start()
    await memory_db.save_fact(ExtractedFact(fact_type="preference", subject="饮品", content="牛奶"))
    assert "更新" in await mem.command("/记住 饮品=红茶")
    assert "更新" in await mem.command("/记住 2天 饮品=咖啡")
    assert "v2" in await mem.command("/记忆")
    assert [f.content for f in await memory_db.get_facts()] == ["咖啡"]
    assert not await mem.filtered([ConversationMessage(content="饮品是红茶")])
    await memory_db._db.execute("UPDATE xb_notes SET expires=?", (int(time.time())-1,))
    await memory_db._db.commit()
    assert not await memory_db.get_facts()
    assert "暂无" in await mem.command("/记忆")
    await mem.command("/记住 饮品=水")
    assert "停用" in await mem.command("/忘记 饮品")
    assert not await memory_db.get_facts()
    assert "没有找到" in await mem.command("/忘记 饮品")
    assert await mem.command("例如 /记住 饮品=咖啡") is None


@pytest.mark.asyncio
async def test_dense_fallback(memory_db):
    class Broken:
        def encode(self, text):
            raise RuntimeError("unavailable")
    mem = ManagedMemory(memory_db, Broken())
    await mem.start()
    assert await mem.rank("散步", {"a":"去散步"}) == (["a"], "fallback")
