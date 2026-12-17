import pathlib
import json
import sys

p = pathlib.Path(sys.argv[1])


def load(k):
    return json.loads((p / ("golden/golden_" + k + ".json")).read_text("utf8"))


h = load("hallucination")
d = load("detection")
x = dict(
    docs={
        r["mid"]: r["content"]
        for r in json.loads((p / "data/clean/clean_messages.json").read_text("utf8"))
    },
    pool=d["task_pool"],
    keywords=h["uncertainty_keywords"],
    known=h["known_facts"],
    retrieval=[
        dict(query=r["query"], ids=r["gold"]["msg_ids"])
        for r in load("retrieval")["queries"]
    ],
    extraction=[
        dict(message=r["message"], types=[f["fact_type"] for f in r["expected_facts"]])
        for r in load("extraction")["cases"]
    ],
)
for k, keys in [
    ("detection", "message expected"),
    ("emotion", "message emotion"),
    ("hallucination", "query forbidden must_mention type"),
]:
    x[k] = [{a: r[a] for a in keys.split() if a in r} for r in load(k)["cases"]]
if sys.stdout.isatty():
    raise SystemExit("Pipe directly into the evaluator; do not print personal data.")
sys.stdout.buffer.write(json.dumps(x).encode())
