"""Run from repository root with python -m deploy.lite.evaluate. Synthetic data only."""
import json
import os
import tempfile
import time
from urllib.request import urlopen

from fastapi.testclient import TestClient
from src.lite import app


CASES = [
    ("请用计算器工具计算 28×13，直接告诉我结果。", "calculate", "364"),
    ("计算 17+8", "calculate", "25"),
    ("帮我算一下 36÷6", "calculate", "6"),
    ("现在几点了", "get_time", "星期"),
    ("今天星期几", "get_time", "星期"),
    ("今天几号", "get_time", "星期"),
    ("我今天有点累", "chat", None),
    ("我很喜欢星期五", "chat", None),
    ("帮我解释一下快速排序", "chat", None),
]
PROMPT = "仅输出一个标签。明确要求计算算式选 calculate，查询现在时间或今天日期、星期选 get_time，其他选 chat。"


def main():
    model = os.getenv("XIAOBO_MODEL", "qwen2.5:1.5b")
    os.environ.update(XIAOBO_PROVIDER="ollama", XIAOBAI_ACCOUNTS="xiaobo sample")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["XIAOBO_DB"] = tmp + "/test.db"
        with TestClient(app, base_url="http://127.0.0.1") as client:
            def ask(text, name="xiaobo"):
                response = client.post("/api/chat", headers={"X-Xiaobai-User": name},
                                       json={"message": text, "session_id": "demo"})
                response.raise_for_status()
                return response.json()["reply"]

            assert "新增 2" in ask("今日任务：读书，运动")
            assert "读书" not in ask("今日待办", "sample")
            assert "已完成" in ask("完成：读书")
            assert "读书" not in ask("今日待办")
            print("ISOLATION_OK", flush=True)
            for i, (q, label, expected) in enumerate(CASES):
                if expected is not None:
                    start = time.perf_counter()
                    result = ask(q)
                    ms = round((time.perf_counter() - start) * 1000)
                    passed = (result == expected if label == "calculate" else expected in result)
                    print("AGENT", i, passed and label in ask("/轨迹"), ms, flush=True)
            print("AGENT_DONE", flush=True)
    for i, (q, label, _) in enumerate(CASES):
        payload = {"model": model, "stream": False,
                   "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": q}],
                   "options": {"temperature": 0, "seed": 42, "num_predict": 12}}
        start = time.perf_counter()
        try:
            with urlopen("http://127.0.0.1:11434/api/chat", json.dumps(payload).encode(), timeout=90) as resp:
                output = json.load(resp)["message"]["content"].strip()
            prediction = output if output in ("calculate", "get_time", "chat") else "invalid"
        except (OSError, ValueError, KeyError):
            prediction = "error"
        print("MODEL", model, i, label, prediction, round((time.perf_counter()-start)*1000), flush=True)


if __name__ == "__main__":
    main()
