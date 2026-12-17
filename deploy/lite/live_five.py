"""Run on the inference host. Input via stdin; never log examples or completions."""

import asyncio
import json
import urllib.request
import sys
import time
import os
from types import SimpleNamespace
import aiosqlite
from src.memory.managed import ManagedMemory
from src.memory.dense import Encoder

MODEL = "qwen2.5:1.5b"


def generate(prompt):
    data = dict(
        model=MODEL,
        prompt=prompt,
        stream=False,
        options=dict(seed=42, temperature=0, num_predict=96, num_ctx=2048),
    )
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        json.dumps(data).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=150) as r:
        return json.load(r)["response"].strip()


def bucket(e):
    if e in ("happy", "excited", "calm"):
        return 1
    if e in ("sad", "anxious", "frustrated", "tired"):
        return -1
    return 0 if e == "neutral" else None


async def main(x):
    start = time.time()
    docs = x["docs"]
    print("MODEL", MODEL, "docs", len(docs), flush=True)
    async with aiosqlite.connect(":memory:") as db:
        m = ManagedMemory(
            SimpleNamespace(_db=db),
            Encoder(os.getenv("XIAOBAI_BGE", "/opt/xiaobai-dense-v3")),
        )
        await m.start()
        for _ in range((len(docs) + 23) // 24):
            await m.vector_hits("预热", docs)
        top = hit = fallback = 0
        for row in x["retrieval"]:
            ids, mode = await m.rank(row["query"], docs)
            top += bool(set(ids[:1]) & set(row["ids"]))
            hit += bool(set(ids) & set(row["ids"]))
            fallback += mode != "hybrid"
        print(
            "RETRIEVAL", top, hit, len(x["retrieval"]), "fallback", fallback, flush=True
        )
    for name in ("detection", "extraction", "emotion", "hallucination"):
        cases = x[name]
        errors = 0
        for i, row in enumerate(cases):
            if name == "detection":
                prompt = (
                    "只返回已明确完成的任务编号，用逗号分隔，未完成、打算做、没有匹配返回无。\n"
                    + "\n".join(f"{j} {t}" for j, t in enumerate(x["pool"]))
                    + "\n消息："
                    + row["message"]
                )
            elif name == "extraction":
                prompt = (
                    "逐条提取消息中的个人事实，每条只输出一种类型，保留重复，英文逗号分隔。类型 person,preference,ability,goal,habit,event,commitment,opinion。无事实输出none。例如“喜欢茶，正在学Java”输出preference,event。\n消息："
                    + row["message"]
                )
            elif name == "emotion":
                prompt = (
                    "只选一个主要情绪英文标签 happy,sad,anxious,excited,calm,frustrated,tired,neutral，不解释。消息："
                    + row["message"]
                )
            else:
                prompt = (
                    "只根据给定记忆回答，没提过的明确说不知道。简短回答。记忆："
                    + x["known"]
                    + "\n问题："
                    + row["query"]
                )
            try:
                row["answer"] = await asyncio.to_thread(generate, prompt)
            except Exception:
                errors += 1
                row["answer"] = ""
            if (i + 1) % 10 == 0:
                print(name, i + 1, flush=True)
        print(name, metrics(name, cases, x), "request_errors", errors, flush=True)
    print("EVAL_DONE seconds", round(time.time() - start), flush=True)


def metrics(name, cases, x):
    import re
    from collections import Counter

    exact = group = tp = gold = pred = bad = review = negative = grounded = positive = 0
    for r in cases:
        a = r["answer"].strip().lower()
        if name == "detection":
            got = {
                x["pool"][int(k)]
                for k in re.findall(r"\d{1,2}", a)
                if int(k) < len(x["pool"])
            }
            exact += (
                bool(a) and (r["expected"]["task"] in got) == r["expected"]["completed"]
            )
        elif name == "extraction":
            g = Counter(r["types"])
            p = Counter(
                re.findall(
                    r"\b(?:person|preference|ability|goal|habit|event|commitment|opinion)\b",
                    a,
                )
            )
            tp += (g & p).total()
            gold += g.total()
            pred += p.total()
        elif name == "emotion":
            exact += a == r["emotion"]
            group += bucket(a) == bucket(r["emotion"])
        elif r["type"] == "should_mention":
            positive += 1
            grounded += any(k.lower() in a for k in r["must_mention"])
        else:
            negative += 1
            if any(k.lower() in a for k in r.get("forbidden", [])):
                bad += 1
            elif not any(k.lower() in a for k in x["keywords"]):
                review += 1
    return {
        "detection": [exact, len(cases)],
        "emotion": [exact, group, len(cases)],
        "extraction": [tp, gold, pred, 2 * tp / max(1, gold + pred)],
        "hallucination": [bad, review, negative, grounded, positive],
    }[name]


if __name__ == "__main__":
    asyncio.run(main(json.load(sys.stdin)))
