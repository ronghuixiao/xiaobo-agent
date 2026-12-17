"""Conservative study routing, document provenance and prospective outcomes."""

import asyncio
import json
import re
import sys
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS xb_documents(
 name TEXT PRIMARY KEY, chunks TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS xb_observed(
 day TEXT, topic TEXT, outcome TEXT, policy TEXT, PRIMARY KEY(day,topic));
CREATE TRIGGER IF NOT EXISTS xb_capture AFTER INSERT ON xb_study
WHEN NEW.kind='study'
BEGIN
 INSERT OR REPLACE INTO xb_observed VALUES(NEW.day,NEW.topic,NEW.value,
 COALESCE((SELECT value FROM xb_study WHERE kind='policy' ORDER BY id DESC LIMIT 1),'v1'));
END;
"""


def route(text):
    s = text.strip().rstrip("。！!").strip()
    if re.fullmatch(
        r"(?:帮我|给我)?(?:安排|生成|看看|制定)?(?:一下)?今天(?:的)?(?:该|要)?复习(?:计划|什么|哪些题)[？?]?",
        s,
    ):
        return "复习计划", ""
    if s in ("我学得怎么样", "看看学习进度", "查看学习进度", "我的学习进度"):
        return "学习进度", ""
    m = re.fullmatch(
        r"(?:帮我)?(?:查查|查一下|搜索|查找)(?:我的)?(?:笔记|资料|知识库)(?:里的|中的|里)?[：: ]?(.{1,80})",
        s,
    )
    if m:
        return "查笔记", m[1]
    m = re.fullmatch(r"(?:帮我)?(?:记下|记一条)笔记[：:](.{1,60}?)[：:](.+)", s)
    if m:
        return "笔记", m[1] + "=" + m[2]
    if re.search(r"^(你|他|她)|[？?]|吗[呀啊]?$|怎么办|怎么做|不要|别帮|不需要", s):
        return
    if re.search(
        r'[/？?假如如果]|要是|明天|昨天|计划|打算|别记|不要|同学|室友|朋友|他说|她说|例如|比如|希望|可能|没有看|没看|不想|别保存|不记录|他今天|她今天|不是|并非|帮我解释|听说|应该|能否|想问|[“”"]',
        s,
    ):
        return
    missed = re.fullmatch(
        r"(?:我|今天|刚才)*(?:没时间|来不及)(?:做|写|复习|练)([\w +#.-]{1,45})", s
    )
    if missed:
        return "作答", missed[1] + "=没时间"
    interview = bool(re.match(r"^(今天)?(面试复盘|面试问了|面试考了)", s))
    s = re.sub(r"^(今天)?(面试复盘|面试问了|面试考了)[：:，, ]*", "", s)
    pairs = []
    for part in re.split("[；;，,、]", s):
        part = re.sub(
            r"^(?:我|今天|刚才|刚刚|又|做了|做|刷了|刷|这道题|把|的| )+",
            "",
            part.strip(),
        )
        for outcome, pattern in [
            ("没时间", r"(?:今天)?(?:没时间|来不及|时间不够)(?:做|写|复习|练)?了?"),
            (
                "遗忘",
                r"(?:又|还是|完全|看了题解还是)?(?:没写出来|写不出来|不会做|没做出来|忘了|没答上来|没答出来|没做对|做错了)",
            ),
            (
                "提示",
                r"(?:又|是)?(?:看了|看|靠|参考了|用了|需要)(?:下|一下)?(?:题解|提示|答案|解析)(?:后|之后)?(?:才|就)?(?:写出来|做出来|答出来|写对|做对|做完|通过)(?:的|了)?",
            ),
            (
                "独立",
                r"(?:我)?(?:自己|独立|一次)(?:就)?(?:写出来|做出来|做完|写对|做对|通过|答出来)(?:的|了)?",
            ),
        ]:
            m = re.fullmatch(r"([\w +#.-]{1,45}?)" + pattern, part)
            if m:
                t = m[1].strip()
                if not t or t.endswith(
                    ("没", "不", "还", "我", "他", "她", "看了题解", "和")
                ):
                    return
                pairs.append(t + "=" + outcome)
                break
        else:
            if interview and re.fullmatch(r"[\w +#.-]{1,45}", part):
                pairs.append(part)
            else:
                return
    if pairs and any("=" in p for p in pairs):
        if interview:
            known = {p.split("=")[0] for p in pairs if "=" in p}
            pairs = [p for p in pairs if p not in known]
        return (
            ("面试复盘", "；".join(pairs))
            if interview or len(pairs) > 1
            else ("作答", pairs[0])
        )


async def outcomes(db):
    from datetime import date

    previous = {}
    stats = {}
    for d, t, r, v in await (
        await db.execute(
            "SELECT day,topic,outcome,policy FROM xb_observed ORDER BY day,topic"
        )
    ).fetchall():
        if r == "没时间":
            continue
        if t in previous:
            day, old, version = previous[t]
            row = stats.setdefault(version, [0, 0, 0, 0, 0])
            row[0] += 1
            row[1] += r == "独立"
            row[2] += r.startswith("遗忘")
            row[3] += (date.fromisoformat(d) - day).days
            row[4] += old != "独立" and r == "独立"
        previous[t] = date.fromisoformat(d), r, v
    lines = ["跨日复测 · 按上一次作答时的策略分组，同日取最终结果，跳过没时间。"]
    for v, (n, passed, forgot, gap, recovered) in sorted(stats.items()):
        lines.append(
            f"{v} · {n} 次复测 · 独立完成 {passed}/{n} · 遗忘 {forgot}/{n} · 转为独立 {recovered} 次 · 平均间隔 {gap / n:.1f} 天"
        )
    if not stats:
        lines.append("样本不足。请隔天在不看答案的情况下重做同一道题，记录真实结果。")
    return "\n".join(lines + ["仅统计启用后自报的表现，不代表策略造成的提升。"])


def parse(name, raw):
    parts = []
    if name.lower().endswith(".pdf"):
        import io
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) > 100:
            raise ValueError()
        sections = (
            (f"第{i}页", p.extract_text()) for i, p in enumerate(reader.pages, 1)
        )
    else:
        sections = []
        heading = "正文"
        lines = []
        for line in raw.decode("utf-8-sig").splitlines():
            if re.match(r"^#{1,6}\s+", line):
                sections.append((heading, "\n".join(lines)))
                heading = line.lstrip("# ").strip()[:48]
                lines = []
            else:
                lines.append(line)
        sections.append((heading, "\n".join(lines)))
    for loc, text in sections:
        text = " ".join(text.split())
        if not text and not name.lower().endswith(".pdf") and loc != "正文":
            text = loc
        for i in range(0, len(text), 120):
            if i and len(text) - i <= 20:
                break
            parts.append(f"【{name} · {loc} · 段{i // 120 + 1}】" + text[i : i + 140])
            if len(parts) > 800:
                raise ValueError()
    if not parts:
        raise ValueError()
    return parts


async def upload(mem, name, raw):
    if (
        not re.fullmatch(r"[\w .()+-]{1,64}\.(?:md|markdown|pdf)", name, re.I)
        or not 0 < len(raw) <= 900000
    ):
        raise ValueError()
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        str(Path(__file__).resolve()),
        name,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(raw), 15)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode:
        raise ValueError()
    chunks = json.loads(out)
    async with mem.lock:
        db = mem.db._db
        n = (
            await (
                await db.execute(
                    "SELECT count(*) FROM xb_documents WHERE name<>?", (name,)
                )
            ).fetchone()
        )[0]
        if n >= 20:
            raise ValueError()
        await db.execute(
            "INSERT OR REPLACE INTO xb_documents VALUES(?,?)", (name, out.decode())
        )
        await db.execute(
            "DELETE FROM xb_vectors WHERE instr(mid,?)=1", ("doc:" + name + ":",)
        )
        await db.commit()
    return len(chunks)


async def chunks(db):
    result = {}
    for name, body in await (
        await db.execute("SELECT name,chunks FROM xb_documents ORDER BY rowid DESC")
    ).fetchall():
        for i, c in enumerate(json.loads(body)):
            result[f"doc:{name}:{i}"] = c
    return result


if __name__ == "__main__":
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    sys.stdout.buffer.write(
        json.dumps(
            parse(sys.argv[1], sys.stdin.buffer.read()), ensure_ascii=False
        ).encode()
    )
