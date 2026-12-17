"""Study journal. One effective assessment per topic per local day."""

import re
from . import study_plus
from datetime import date, datetime, timedelta, timezone

SCHEMA = """CREATE TABLE IF NOT EXISTS xb_study(
 id INTEGER PRIMARY KEY, day TEXT, kind TEXT, topic TEXT, value TEXT,
 UNIQUE(day, kind, topic));"""
SCHEMA += study_plus.SCHEMA
# daily budget, independent multiplier, hint gap
POLICY = {"v1": (3, 2, 2), "v2": (5, 3, 3)}
RESULTS = ("独立", "提示", "遗忘", "没时间")
# example input, dependency, output
SKILLS = {
    "学习效果": ("", "results", "查看跨日独立复测"),
    "资料": ("", "library", "已导入文档"),
    "删资料": ("笔记.md", "remove", "删除文档及向量"),
    "查资料": ("快排", "rank", "原文及出处"),
    "学习": ("", "registry", "操作说明"),
    "错题": ("接雨水=不会移动指针", "journal", "错因与下次练习"),
    "面试复盘": ("快排=遗忘；Redis=提示；网络", "journal", "分题记录"),
    "作答": ("快排=独立", "journal", "更新掌握度"),
    "加入计划": ("", "tasks", "把到期题加入今日待办"),
    "复习计划": ("", "schedule", "到期清单"),
    "学习进度": ("", "schedule", "掌握度与日期"),
    "笔记": ("快排=先分区再递归", "notes", "新增或覆盖同名笔记"),
    "删笔记": ("快排", "notes", "移除笔记"),
    "查笔记": ("快排", "rank", "带来源的片段"),
    "回放": ("", "schedule", "对比策略"),
    "策略": ("v2", "policy", "切换版本"),
    "回滚": ("", "policy", "恢复上一版本"),
}


def trigger(text):
    m = re.fullmatch(r"(/?)(\w+)(?:[\s：:]+(.*))?", text.strip(), re.S)
    if (
        m
        and m[2] in SKILLS
        and (m[1] or m[2] in ("错题", "面试复盘", "复习计划", "学习进度"))
    ):
        return m[2], (m[3] or "").strip()
    return study_plus.route(text)


def replay(days, version, today):
    budget, factor, hint = POLICY[version]
    state, recent, done, total = {}, [], 0, 0
    day = min([today, *days])
    while day <= today:
        answers = days.get(day, {})
        ratio = sum(recent) / len(recent) if recent else 1
        cap = budget - (2 if ratio < 0.5 else int(ratio < 0.8))
        due = sorted((s[0], t) for t, s in state.items() if s[0] <= day)
        plan = [t for _, t in due[:cap]]
        if day < today and plan:
            n = sum(answers.get(t) in RESULTS[:3] for t in plan)
            done += n
            total += len(plan)
            recent = (recent + [n / len(plan)])[-7:]
        for t, r in answers.items():
            _, gap, level = state.get(t, (day, 1, 0))
            if r == "独立":
                gap, level = min(60, gap * factor), min(3, level + 1)
            elif r == "提示":
                gap, level = hint, min(1, level)
            elif r == "遗忘":
                gap, level = 1, max(0, level - 1)
            state[t] = (day if r == "没时间" else day + timedelta(days=gap), gap, level)
        day += timedelta(days=1)
    return (
        state,
        [t for t in plan if t not in answers],
        f"{version} · 今日上限 {cap} · 历史模拟完成 {done}/{total}",
    )


async def rows(db):
    return await (
        await db.execute("SELECT day,kind,topic,value FROM xb_study ORDER BY id")
    ).fetchall()


async def documents(db):
    docs = await study_plus.chunks(db)
    for day, k, t, v in reversed(await rows(db)):
        if k == "note":
            for i in range(0, len(v), 120):
                docs[f"n:{t}:{i}"] = f"【笔记·{t}】{v[i : i + 140]}"
        elif k == "study":
            docs.setdefault("s:" + t, f"【学习·{day}】{t} {v}")
    return docs


async def run(mem, name, arg):
    if name in ("查笔记", "查资料"):
        return await execute(mem, name, arg, date.today())
    async with mem.lock:
        return await execute(
            mem, name, arg, datetime.now(timezone(timedelta(hours=8))).date()
        )


async def execute(mem, name, arg, today):
    db = mem.db._db
    sample, tool, _ = SKILLS[name]
    usage = f"用法 /{name} {sample}"
    if bool(sample) != bool(arg) or len(arg) > 3000:
        return usage
    if name == "学习":
        return (
            "\n".join(f"/{k} {a} · {b}" for k, (a, _, b) in SKILLS.items())
            + "\n作答可选 独立、提示、遗忘、没时间。同日同题以最后一次为准。"
        )
    if tool == "results":
        return await study_plus.outcomes(db)
    if tool == "library":
        names = await (
            await db.execute("SELECT name FROM xb_documents ORDER BY name")
        ).fetchall()
        return (
            "\n".join(r[0] for r in names)
            or "暂无资料，请点击导入上传 PDF 或 Markdown。"
        )
    if tool == "remove":
        result = await db.execute("DELETE FROM xb_documents WHERE name=?", (arg,))
        await db.execute(
            "DELETE FROM xb_vectors WHERE instr(mid,?)=1", ("doc:" + arg + ":",)
        )
        await db.commit()
        return "已删除资料 " + arg if result.rowcount else "未找到同名资料"
    if tool == "rank":
        docs = {
            k: v
            for k, v in (await documents(db)).items()
            if k.startswith(("n:", "doc:"))
        }
        ids, mode = await mem.rank(arg, docs)
        return "\n".join([mode] + [docs[k] for k in ids]) if ids else "暂无匹配笔记"
    if tool == "notes":
        t, sep, v = arg.partition("=")
        t = t.strip()
        if (
            not 1 <= len(t) <= 60
            or (name == "笔记" and not v.strip())
            or (name == "删笔记" and sep)
        ):
            return usage
        if name == "笔记":
            await db.execute(
                "INSERT OR REPLACE INTO xb_study VALUES(NULL,'','note',?,?)",
                (t, v.strip()),
            )
        else:
            await db.execute("DELETE FROM xb_study WHERE kind='note' AND topic=?", (t,))
        await db.execute(
            "DELETE FROM xb_vectors WHERE instr(mid,?)=1", ("n:" + t + ":",)
        )
        await db.commit()
        return ("已保存笔记 " if name == "笔记" else "已移除笔记 ") + t
    data = await rows(db)
    versions = ["v1"] + [v for _, k, _, v in data if k == "policy"]
    if tool == "policy":
        if name == "回滚" and len(versions) < 2:
            return "暂无可回滚版本"
        new = versions[-2] if name == "回滚" else arg
        if new not in POLICY:
            return "可选 v1 或 v2"
        if new != versions[-1]:
            await db.execute(
                "INSERT INTO xb_study VALUES(NULL,?,'policy',?,?)",
                (today.isoformat(), str(len(versions)), new),
            )
            await db.commit()
        return "当前策略 " + new
    batch = {}
    if tool == "journal":
        for item in re.split("[；;\n]", arg) if name == "面试复盘" else [arg]:
            t, sep, v = item.partition("=")
            t, v = t.strip(), v.strip()
            if not 1 <= len(t) <= 60 or t in batch or len(batch) >= 20:
                return usage
            if not sep and name == "面试复盘":
                batch[t] = "未评价"
            elif name == "错题" and v:
                batch[t] = "遗忘 " + v
            elif v in RESULTS and name != "错题":
                batch[t] = v
            else:
                return usage + "。结果可选 独立、提示、遗忘、没时间"
        values = [
            (today.isoformat(), "mention" if v == "未评价" else "study", t, v)
            for t, v in batch.items()
        ]
        marks = ",".join(["(NULL,?,?,?,?)"] * len(values))
        await db.execute(
            "INSERT OR REPLACE INTO xb_study VALUES " + marks,
            [a for row in values for a in row],
        )
        await db.commit()
        data = await rows(db)
    days = {}
    for d, k, t, v in data:
        if k == "study":
            days.setdefault(date.fromisoformat(d), {})[t] = v.split()[0]
    if name == "回放":
        return "按历史作答模拟，未记录按未完成计，不代表学习收益。\n" + "\n".join(
            replay(days, v, today)[2] for v in POLICY
        )
    state, plan, stats = replay(days, versions[-1], today)

    def describe(t):
        due, _, level = state[t]
        return f"{t} · 掌握 {level}/3 · {('基础拆解', '同类练习', '独立重做', '进阶变式')[level]} · {due}"

    if batch:
        return "\n".join(
            v + " · " + (t if v == "未评价" else describe(t)) for t, v in batch.items()
        )
    if name == "加入计划":
        if not plan:
            return "今天没有待加入的复习题"
        import uuid

        day = today.isoformat()
        existing = {
            r["title"] for r in await mem.db.get_tasks_for_date(day, task_type="user")
        }
        titles = ["复习 " + t for t in plan]
        for title in titles:
            if title not in existing:
                await mem.db.save_task(
                    title=title,
                    date_str=day,
                    task_type="user",
                    task_id=f"user-{uuid.uuid4()}",
                )
        actual = {
            r["title"] for r in await mem.db.get_tasks_for_date(day, task_type="user")
        }
        return (
            "今日清单已有 "
            + str(sum(t in actual for t in titles))
            + " 项复习任务。完成后请用 /作答 记录表现。"
        )
    topics = plan if name == "复习计划" else sorted(state, key=lambda t: state[t][0])
    return "\n".join(
        [stats]
        + ([describe(t) for t in topics[:50]] or ["暂无条目，输入 /学习 查看用法"])
    )
