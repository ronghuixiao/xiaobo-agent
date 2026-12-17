"""Use the deployed extractor prompt and task-list template in an offline replay."""

import json
import urllib.request
from collections import Counter
from src.companion.extractor import EXTRACTION_PROMPT


def chat(prompt, limit):
    payload = dict(
        model="qwen2.5:1.5b",
        stream=False,
        messages=[dict(role="user", content=prompt)],
        options=dict(temperature=0.1, seed=42, num_predict=limit, num_ctx=3072),
    )
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        json.dumps(payload).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.load(r)
    return data["message"]["content"].strip(), data.get("done_reason") == "length"


def compare(x):
    ids = {f"eval-{i:02d}": t for i, t in enumerate(x["pool"])}
    tasks = "\n".join(f"- {k}: {t}" for k, t in ids.items())
    c = Counter()
    for row in x["detection"]:
        prompt = f"""判断用户消息中是否表达了某个任务已完成。
今天的待办任务：
{tasks}
用户消息："{row["message"]}"
规则：
- 判断是否表达"完成了/做完了/搞定了/OK了/结束了/通过了/交了/过了"等任何完成含义
- 只匹配列表中的任务
- 返回JSON数组，格式为[{{"task_id": "xxx", "completed": true}}]，没有匹配返回[]
只返回JSON。"""
        a, cut = chat(prompt, 96)
        c["cut"] += cut
        try:
            items = json.loads(a[a.index("[") : a.rindex("]") + 1])
            matches = {
                ids[i["task_id"]]
                for i in items
                if i.get("completed") is True and i.get("task_id") in ids
            }
        except (ValueError, TypeError, AttributeError):
            c["invalid"] += 1
            matches = set()
        y = row["expected"]
        c[
            ("t" if (y["task"] in matches) == y["completed"] else "f")
            + ("p" if y["task"] in matches else "n")
        ] += 1
    print("TASK_CHAT", dict(c), flush=True)
    c = Counter()
    for row in x["extraction"]:
        prompt = EXTRACTION_PROMPT.format(
            message=row["message"], current_time="2026-12-17 12:00"
        )
        a, cut = chat(prompt, 384)
        c["cut"] += cut
        try:
            if a.startswith("```"):
                a = a.split("\n", 1)[-1].removesuffix("```")
            facts = json.loads(a).get("facts", [])
            pred = Counter(f.get("fact_type", "event") for f in facts)
        except (ValueError, TypeError, AttributeError):
            c["invalid"] += 1
            pred = Counter()
        gold = Counter(row["types"])
        c["tp"] += (pred & gold).total()
        c["pred"] += pred.total()
        c["gold"] += gold.total()
        c["n"] += 1
        if c["n"] % 5 == 0:
            print("FACT_CHAT", dict(c), flush=True)
    print("COMPARE_DONE", flush=True)


if __name__ == "__main__":
    import sys

    compare(json.load(sys.stdin))
