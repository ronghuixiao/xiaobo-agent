"""Offline regression. Read private labels and separate predictions, print only aggregates."""

from collections import Counter
from pathlib import Path
import json
import sys


def evaluate(folder, predictions):
    def load(name):
        return json.loads((Path(folder) / f"golden_{name}.json").read_text("utf-8-sig"))

    def examples(name, key):
        data = load(name)
        for row in data.get("cases", data.get("queries")):
            yield row, predictions[name][row[key]]

    def rate(flags):
        return [sum(flags), len(flags)]

    tp = expected = predicted = 0
    for r, p in examples("extraction", "eid"):
        gold = Counter(f["fact_type"] for f in r["expected_facts"])
        actual = Counter(f["fact_type"] for f in p)
        tp += (actual & gold).total()
        expected += gold.total()
        predicted += actual.total()
    keywords = load("hallucination")["uncertainty_keywords"]
    suspect = []
    for r, p in examples("hallucination", "hid"):
        if r["type"] == "should_mention":
            continue
        answer = p.casefold()
        suspect.append(
            any(k.casefold() in answer for k in r.get("forbidden", []))
            or not any(k.casefold() in answer for k in keywords)
        )
    return {
        "retrieval_hit@5": rate(
            [
                bool(set(p[:5]) & set(r["gold"]["msg_ids"]))
                for r, p in examples("retrieval", "qid")
            ]
        ),
        "task_accuracy": rate(
            [
                (r["expected"]["task"] in p) == r["expected"]["completed"]
                for r, p in examples("detection", "did")
            ]
        ),
        "emotion_accuracy": rate(
            [p == r["emotion"] for r, p in examples("emotion", "eid")]
        ),
        "fact_type_f1": 2 * tp / max(1, expected + predicted),
        "suspected_hallucination": rate(suspect),
    }


if __name__ == "__main__":
    print(
        json.dumps(
            evaluate(sys.argv[1], json.loads(Path(sys.argv[2]).read_text("utf-8-sig"))),
            indent=2,
        )
    )
