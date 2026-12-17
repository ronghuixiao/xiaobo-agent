"""Per-account explicit preferences and bounded hybrid retrieval."""
import asyncio
import hashlib
import logging
import re
import time
from .bm25 import BM25

SCHEMA = """
CREATE TABLE IF NOT EXISTS xb_notes(
 topic TEXT PRIMARY KEY, body TEXT, revision INTEGER NOT NULL, expires INTEGER,
 changed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS xb_vectors(
 mid TEXT PRIMARY KEY, digest TEXT NOT NULL, vec BLOB NOT NULL);
"""
log = logging.getLogger(__name__)


class ManagedMemory:
    def __init__(self, db, encoder=None):
        self.db = db
        self.encoder = encoder
        self.lock = asyncio.Lock()

    async def start(self):
        from src.companion.growth import SCHEMA as STUDY
        await self.db._db.executescript(SCHEMA + STUDY)
        await self.db._db.commit()

    async def notes(self):
        cur = await self.db._db.execute(
            "SELECT topic,body,revision,expires,changed FROM xb_notes ORDER BY changed DESC,topic")
        return [dict(r) for r in await cur.fetchall()]

    @staticmethod
    def active(row):
        return row["body"] is not None and (row["expires"] is None or row["expires"] > time.time())

    async def command(self, text):
        text = text.strip()
        if text.startswith("/回忆 "):
            messages = await self.filtered(await self.db.get_messages(limit=500))
            docs = {m.id:m.content for m in messages if m.role == "user"}
            ids, mode = await self.rank(text[4:].strip(), docs)
            lines = [f"{messages_by_id.timestamp:%m-%d} · {messages_by_id.content[:100]}"
                     for key in ids for messages_by_id in messages if messages_by_id.id == key]
            return f"相近的历史原话（{mode}）\n" + ("\n".join(lines) or "暂无匹配记录。")
        if text == "/记忆":
            lines = []
            for row in await self.notes():
                if self.active(row):
                    ttl = time.strftime(" · %m-%d %H:%M 到期", time.localtime(row["expires"])) if row["expires"] else ""
                    lines.append(f'{row["topic"]} = {row["body"]} · v{row["revision"]}{ttl}')
            return "\n".join(lines) or "暂无有效的手动记忆。"
        if not text.startswith(("/记住", "/忘记")):
            return None
        put = re.fullmatch(r"/记住(?:\s+(\d{1,3})天)?\s+([^=\n]{1,40})=(.{1,300})", text)
        drop = re.fullmatch(r"/忘记\s+([^=\n]{1,40})", text)
        if not put and not drop:
            return "请用 /记住 饮品=红茶、/记住 7天 目标=复习 或 /忘记 饮品"
        topic = (put[2] if put else drop[1]).strip()
        body = put[3].strip() if put else None
        days = int(put[1]) if put and put[1] else None
        if not topic or body == "" or days == 0:
            return "主题和内容不能为空，有效期至少一天。"
        now = int(time.time())
        async with self.lock:
            db = self.db._db
            if drop:
                cur = await db.execute(
                    "UPDATE xb_notes SET body=NULL,expires=NULL,changed=?,revision=revision+1 "
                    "WHERE topic=? AND body IS NOT NULL", (now, topic))
                await db.commit()
                return ("已停用这条手动记忆，聊天原文仍保留。" if cur.rowcount
                        else "没有找到这个主题的手动记忆。")
            await db.execute(
                "INSERT INTO xb_notes VALUES(?,?,1,?,?) ON CONFLICT(topic) DO UPDATE SET "
                "body=excluded.body, revision=revision+1,expires=excluded.expires,changed=excluded.changed",
                (topic, body, now+days*86400 if days else None, now))
            await db.commit()
            return f"已更新「{topic}」，同名旧值已替换。"

    async def filtered(self, messages):
        keys = [r["topic"].casefold() for r in await self.notes()]
        return [m for m in messages if not any(k in m.content.casefold() for k in keys)]

    async def rank(self, query, docs):
        if not docs:
            return [], "empty"
        bm = BM25()
        bm.index(list(docs), list(docs.values()))
        sparse = [k for k, score in bm.search(query, top_k=15) if score > 0]
        if self.encoder is None:
            return sparse[:5], "bm25"
        try:
            async with asyncio.timeout(4):
                async with self.lock:
                    dense = await self.vector_hits(query, {**{k: docs[k] for k in sparse}, **docs})
        except Exception as exc:
            log.warning("BGE fallback %s", type(exc).__name__)
            return sparse[:5], "fallback"
        # Weighted reciprocal rank fusion, deterministic tie breaking.
        scores = {}
        for weight, hits in ((0.6, dense), (0.4, sparse)):
            for i, key in enumerate(hits):
                scores[key] = scores.get(key, 0) + weight/(10+i+1)
        return sorted(scores, key=scores.get, reverse=True)[:5], "hybrid"

    async def vector_hits(self, query, docs):
        import numpy as np
        db = self.db._db
        encode = self.encoder.encode
        q = await asyncio.to_thread(encode, "为这个句子生成表示以用于检索相关文章："+query)
        cur = await db.execute("SELECT mid,digest,vec FROM xb_vectors")
        cache = {mid:(d,v) for mid,d,v in await cur.fetchall()}
        scores, updates = [], []
        for mid, text in docs.items():
            digest = hashlib.sha256(("bge-small-zh-v1.5:128:"+text).encode()).hexdigest()
            if mid in cache and cache[mid][0] == digest:
                vec = np.frombuffer(cache[mid][1], dtype="<f4")
            elif len(updates) < 24:
                vec = await asyncio.to_thread(encode, text)
                updates.append((mid,digest,vec.astype("<f4").tobytes()))
            else:
                continue
            score = float(q@vec)
            if score >= 0.35:
                scores.append((mid,score))
        if updates:
            await db.executemany("INSERT OR REPLACE INTO xb_vectors VALUES(?,?,?)", updates)
        stale = set(cache)-set(docs) if len(cache)>2000 else set()
        if stale:
            await db.executemany("DELETE FROM xb_vectors WHERE mid=?", [(k,) for k in stale])
        if updates or stale:
            await db.commit()
        return [k for k,_ in sorted(scores, key=lambda x:-x[1])[:15]]
