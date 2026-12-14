"""Generate routing predictions using a preinstalled local Ollama model only."""
import argparse
import asyncio
import json
import math
import time
from pathlib import Path

from src.llm.base import ChatMessage
from src.llm.ollama import OllamaProvider
from src.tools.builtin import build_registry
from tests.eval.tool_routing import CASES, score


def routing_prompt():
    tools = build_registry(None).to_schemas()
    return (
        '只选择路由。只输出一个 JSON 对象，键为 tool 和 args。不要附上解释或代码围栏。'
        '无须工具的闲聊选 chat，缺必要信息或日期无效选 clarify，两者的 args 均为 {}。'
        '相对日期保留 today 或 tomorrow，绝对日期用 YYYY-MM-DD。数学表达式不含空格。'
        '可用工具如下。' + json.dumps(tools, ensure_ascii=False)
    )


def parse_prediction(text):
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        return None, None
    if (not isinstance(obj, dict) or set(obj) != {"tool", "args"}
            or not isinstance(obj["tool"], str) or not isinstance(obj["args"], dict)):
        return None, None
    return obj["tool"], obj["args"]


async def evaluate(provider, output):
    prompt = routing_prompt()
    rows = []
    with output.open("x", encoding="utf-8") as fp:
        for key, question, _, _ in CASES:
            start = time.perf_counter()
            response = await provider.chat([
                ChatMessage(role="system", content=prompt),
                ChatMessage(role="user", content=question),
            ], temperature=0.0, max_tokens=128)
            ms = round((time.perf_counter() - start) * 1000, 2)
            name, args = parse_prediction(response.content)
            row = dict(id=key, model=provider.name, tool=name, args=args, elapsed_ms=ms)
            fp.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows.append(row)
    times = sorted(r["elapsed_ms"] for r in rows)
    return dict(score(rows), model=provider.name, invalid=sum(r["tool"] is None for r in rows),
                p95_ms=times[math.ceil(len(times) * .95) - 1])


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    provider = OllamaProvider(base_url="http://127.0.0.1:11434", model=args.model)
    try:
        if not await provider.health_check():
            raise SystemExit("本机 Ollama 服务不可用，未执行评测。")
        report = await evaluate(provider, args.output)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        await provider.close()


if __name__ == "__main__":
    asyncio.run(main())
