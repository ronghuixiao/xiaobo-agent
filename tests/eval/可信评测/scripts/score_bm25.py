"""Reproduce keyword-only retrieval on the frozen local snapshot, without a model."""

import json
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVAL_DIR.parents[2]))

from src.memory.bm25 import BM25


def main():
    snapshot = EVAL_DIR / "data" / "raw" / "raw_messages.json"
    labels = EVAL_DIR / "golden" / "golden_retrieval.json"
    if not snapshot.is_file() or not labels.is_file():
        raise SystemExit("BM25 评测需要本地授权的消息副本与标注，两者均不随仓库发布。")
    rows = json.loads(snapshot.read_text(encoding="utf-8"))
    queries = json.loads(labels.read_text(encoding="utf-8"))["queries"]
    ids = [row["mid"] for row in rows]
    if len(set(ids)) != len(ids) or not queries:
        raise ValueError("Duplicate message IDs or empty query set")
    ranker = BM25()
    ranker.index(ids, [row["content"] for row in rows])
    hits = {1: 0, 5: 0}
    targets = set()
    for item in queries:
        gold = set(item["gold"]["msg_ids"])
        if len(gold) != 1 or not gold.issubset(ids):
            raise ValueError(f"Expected one valid target for {item['qid']}")
        targets.update(gold)
        result = [mid for mid, _ in ranker.search(item["query"], top_k=5)]
        for k in hits:
            hits[k] += bool(gold.intersection(result[:k]))
    print(f"messages={len(rows)}, targets={len(targets)}, "
          f"reviewed={sum(q.get('reviewed') is True for q in queries)}/{len(queries)}")
    for k, count in hits.items():
        print(f"BM25 Recall@{k}: {count}/{len(queries)} = {count/len(queries):.1%}")


if __name__ == "__main__":
    main()
