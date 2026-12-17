"""Create a source-only Linux release from an explicit manifest."""
import argparse
import hashlib
import io
from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[2]
MODULES = {
    "config": "__init__ settings",
    "src": "__init__ lite",
    "src/api": "__init__ chat",
    "src/companion": "__init__ handler study_plus growth harness evolution extractor task_manager daily_report emotion_tracker scheduler",
    "src/llm": "__init__ base factory ollama openai_provider resilience retry",
    "src/memory": "__init__ base database bm25 embedding_cache dense managed",
    "src/tools": "__init__ base executor registry",
    "src/tools/builtin": "__init__ time_tool memory_tool calculator task_query",
}
ASSETS = ["prepare_five.py","compare_prompts.py","live_five.py", "score_five.py", "STUDY.md", "metrics-v3.json", "baselines.py", "round2.py", "train_router.py", "router_data.py", "bench.py", "evaluate.py", "api.env.example", "ollama.env.example", "requirements.txt", "xiaobo-lite.service", "README.md"]


def build(output):
    paths = [f"{folder}/{name}.py" for folder, names in MODULES.items() for name in names.split()]
    paths.extend("deploy/lite/" + name for name in ASSETS)
    with tarfile.open(output, "x:gz") as archive:
        for name in paths:
            path = ROOT / name
            if path.resolve() != path:
                raise ValueError(f"Unexpected link: {name}")
            data = path.read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo("xiaobo-lite/" + name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))
    print(len(paths), "files, SHA256", hashlib.sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
