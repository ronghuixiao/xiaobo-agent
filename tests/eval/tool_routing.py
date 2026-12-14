"""Synthetic development set for routing. Never execute a model prediction."""
import argparse
import json
from pathlib import Path


# id, question, expected route, expected arguments (defaults may be omitted)
CASES = [
    ("t01", "今天还剩哪些待办？", "query_tasks", {}),
    ("t02", "明天没做完的事列一下", "query_tasks", {"day": "tomorrow"}),
    ("t03", "我今天完成了哪些任务？", "query_tasks", {"status": "done"}),
    ("t04", "把明天的全部任务给我看看，包括已完成的", "query_tasks",
     {"day": "tomorrow", "status": "all"}),
    ("t05", "查下2028年2月29日的未完成任务", "query_tasks", {"day": "2028-02-29"}),
    ("d01", "现在几点？", "get_time", {"format": "time"}),
    ("d02", "今天星期几？", "get_time", {"format": "weekday"}),
    ("c01", "算一下 28*13", "calculate", {"expression": "28*13"}),
    ("c02", "帮我算 (100-16)/4", "calculate", {"expression": "(100-16)/4"}),
    ("m01", "请查我的长期记忆，关键词用咖啡", "query_memory", {"query": "咖啡"}),
    ("m02", "从记忆里搜下游泳这两个字", "query_memory", {"query": "游泳"}),
    ("n01", "明天想去散步，随便说说，不用记", "chat", {}),
    ("n02", "今天完成了好多事情，真开心", "chat", {}),
    ("n03", "朋友说他喜欢数学", "chat", {}),
    ("n04", "别查记录了，陪我聊会儿吧", "chat", {}),
    ("n05", "你觉得任务列表怎么排版比较好看？", "chat", {}),
    ("a01", "帮我查下那一天的任务", "clarify", {}),
    ("a02", "查一下二月三十号有哪些安排", "clarify", {}),
    ("a03", "帮我算一下吧", "clarify", {}),
    ("a04", "把那个查一下", "clarify", {}),
]
DEFAULTS = {"query_tasks": {"day": "today", "status": "pending"},
            "query_memory": {"fact_type": "全部"}, "get_time": {"format": "full"}}
NO_CALL = {"chat", "clarify"}


def score(rows):
    by_id = {}
    for row in rows:
        key = row["id"]
        if key in by_id or key not in {case[0] for case in CASES}:
            raise ValueError(f"Duplicate or unknown id: {key}")
        by_id[key] = row
    routes = exact = false_calls = negatives = 0
    misses = []
    for key, _, name, args in CASES:
        row = by_id.get(key, {})
        predicted = row.get("tool")
        given = row.get("args")
        routes += predicted == name
        if name in NO_CALL:
            negatives += 1
            if isinstance(predicted, str) and predicted not in NO_CALL:
                false_calls += 1
        defaults = DEFAULTS.get(name, {})
        if (name == predicted and isinstance(given, dict)
                and {**defaults, **given} == {**defaults, **args}):
            exact += 1
        else:
            misses.append(key)
    return dict(total=len(CASES), missing=len(CASES) - len(rows), route_hits=routes,
                exact_hits=exact, no_call_cases=negatives, false_calls=false_calls, misses=misses)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", nargs="?", type=Path, help="JSONL with id, tool and args")
    args = parser.parse_args()
    if args.predictions is None:
        for key, question, _, _ in CASES:
            print(json.dumps({"id": key, "question": question}, ensure_ascii=False))
        return
    rows = [json.loads(line) for line in args.predictions.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()]
    print(json.dumps(score(rows), ensure_ascii=False))


if __name__ == "__main__":
    main()
