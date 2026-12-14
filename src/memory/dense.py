"""CPU-only BGE-small-zh-v1.5. No network calls or remote Python model code."""
from pathlib import Path
import json

import numpy as np
from tokenizers import Tokenizer


class Weights:
    def __init__(self, root):
        path = Path(root) / "model.safetensors"
        with path.open("rb") as file:
            size = int.from_bytes(file.read(8), "little")
            if not 0 < size < 16_000_000:
                raise ValueError("bad header")
            self.header = json.loads(file.read(size))
        self.buf = np.memmap(path, mode="r", dtype="u1", offset=8 + size)
        self.tok = Tokenizer.from_file(str(Path(root) / "tokenizer.json"))

    def __getitem__(self, key):
        item = self.header[key]
        a, b = item["data_offsets"]
        dtype = {"F32": "<f4", "BF16": "<u2", "F16": "<f2"}[item["dtype"]]
        return self.buf[a:b].view(dtype).reshape(item["shape"])


def softmax(x):
    exp = np.exp(x - x.max(axis=-1, keepdims=True))
    return exp / exp.sum(axis=-1, keepdims=True)


class Encoder(Weights):
    def __init__(self, root):
        super().__init__(root)
        self.tok.enable_truncation(max_length=128)
        self.prefix = "bert." if "bert.embeddings.word_embeddings.weight" in self.header else ""

    def encode(self, text):
        ids = self.tok.encode(text[:1024]).ids
        n = len(ids)
        w = self

        def norm(x, key):
            centered = x - x.mean(-1, keepdims=True)
            return (centered / np.sqrt((centered**2).mean(-1, keepdims=True) + 1e-12)
                    * w[key + ".weight"] + w[key + ".bias"])

        p = self.prefix + "embeddings."
        x = norm(w[p+"word_embeddings.weight"][ids] + w[p+"position_embeddings.weight"][:n]
                 + w[p+"token_type_embeddings.weight"][0], p+"LayerNorm")
        for i in range(4):
            p = self.prefix + f"encoder.layer.{i}."

            def linear(z, key):
                return z @ w[p+key+".weight"].T + w[p+key+".bias"]

            q, k, v = [linear(x, "attention.self."+t).reshape(n, 8, 64).transpose(1, 0, 2)
                       for t in ("query", "key", "value")]
            a = softmax((q @ k.transpose(0, 2, 1)) / 8) @ v
            y = linear(a.transpose(1, 0, 2).reshape(n, 512), "attention.output.dense")
            x = norm(x+y, p+"attention.output.LayerNorm")
            z = linear(x, "intermediate.dense")
            z = 0.5*z*(1+np.tanh(0.79788456*(z+0.044715*z**3)))
            x = norm(x+linear(z, "output.dense"), p+"output.LayerNorm")
        return x[0] / max(float(np.linalg.norm(x[0])), 1e-12)
