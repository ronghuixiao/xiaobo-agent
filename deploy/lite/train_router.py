"""Qwen2.5-0.5B-Instruct: rank-4 LoRA on the last MLP down_proj.
The six labels are single-token choices. Train CE over these six logits only.
"""
import sys
from pathlib import Path
import json
import numpy as np
from src.memory.dense import Weights, softmax
from .router_data import TRAIN, DEV, TEST, rows

PROMPT = ("<|im_start|>system\n将用户意图归类，仅输出一个字母。A算术计算 B时间日期 "
          "C查询日程任务 D查询个人记忆 E日常聊天 F信息不足需要澄清<|im_end|>\n"
          "<|im_start|>user\n{}<|im_end|>\n<|im_start|>assistant\n")


def fp(x):
    if x.dtype == np.uint16:
        return (x.astype(np.uint32) << 16).view(np.float32)
    return x.astype(np.float32, copy=False)


def rms(x):
    return x / np.sqrt((x*x).mean(-1, keepdims=True)+1e-6)


def features(w, texts):
    seqs = [w.tok.encode(PROMPT.format(t)).ids for t in texts]
    n, b = max(map(len, seqs)), len(texts)
    ids = np.array([s + [0]*(n-len(s)) for s in seqs])
    x = fp(w["model.embed_tokens.weight"][ids])
    pos = np.arange(n, dtype="f")[:, None] * 1e6**(-np.arange(32, dtype="f")/32)
    c, s = np.cos(pos), np.sin(pos)
    mask = np.triu(np.full((n, n), -1e9, dtype="f"), k=1)

    def rope(t):
        a, d = np.split(t, 2, axis=-1)
        return np.concatenate([a*c-d*s, a*s+d*c], axis=-1)

    for i in range(24):
        p = f"model.layers.{i}."
        def proj(z, name):
            weight = fp(w[p+name+".weight"])
            return (z.reshape(-1, z.shape[-1]) @ weight.T).reshape(*z.shape[:-1], -1)

        z = rms(x)*fp(w[p+"input_layernorm.weight"])
        def att(key):
            name = "self_attn."+key+"_proj"
            y = proj(z, name)+fp(w[p+name+".bias"])
            return y.reshape(b, n, -1, 64).transpose(0, 2, 1, 3)

        q = rope(att("q"))
        k = np.repeat(rope(att("k")), 7, axis=1)
        v = np.repeat(att("v"), 7, axis=1)
        a = softmax((q @ k.swapaxes(-1, -2))/8+mask) @ v
        x += proj(a.transpose(0, 2, 1, 3).reshape(b, n, 896), "self_attn.o_proj")
        if i == 23:
            x = x[np.arange(b), [len(t)-1 for t in seqs]]
        z = rms(x)*fp(w[p+"post_attention_layernorm.weight"])
        g = proj(z, "mlp.gate_proj")
        h = g/(1+np.exp(-np.clip(g, -70, 70)))*proj(z, "mlp.up_proj")
        x += proj(h, "mlp.down_proj")
        if i % 6 == 5:
            print("frozen layers", i+1, flush=True)
    labels = [w.tok.encode(t, add_special_tokens=False).ids for t in "ABCDEF"]
    assert all(len(t) == 1 for t in labels)
    head = fp(w["model.embed_tokens.weight"][np.array(labels)[:, 0]])*fp(w["model.norm.weight"])
    return h, x, head.T


def score(pred, y):
    conf = np.zeros((6, 6), dtype=int)
    np.add.at(conf, (y, pred), 1)
    f1 = 2*conf.diagonal()/np.maximum(1, conf.sum(0)+conf.sum(1))
    return dict(correct=int((pred==y).sum()), n=len(y), macro_f1=round(float(f1.mean()), 4),
                false_calls=int(((y>=4) & (pred<4)).sum()), matrix=conf.tolist())


def main(folder):
    data = rows(TRAIN)+rows(DEV)+rows(TEST)
    texts, targets = zip(*data)
    assert len(texts) == len(set(texts))
    n, m = len(rows(TRAIN)), len(rows(TRAIN))+len(rows(DEV))
    y = np.array(targets)
    h, x, head = features(Weights(folder), texts)
    assert np.isfinite(x).all()
    rng = np.random.default_rng(42)
    a = rng.normal(0, 0.01, (h.shape[1], 4)).astype("f")
    b = np.zeros((4, x.shape[1]), dtype="f")
    moments = [[np.zeros_like(z), np.zeros_like(z)] for z in (a,b)]
    best = float("inf")
    for step in range(101):
        z = x[:m]+(h[:m]@a)@b
        norm = rms(z)
        probs = softmax(norm@head)
        loss = -np.log(probs[np.arange(m), y[:m]]+1e-30)
        val = float(loss[n:].mean())
        if step % 20 == 0:
            print("epoch", step, "train", round(float(loss[:n].mean()), 4), "dev", round(val, 4))
        if val < best:
            best = val
            np.savez("router.npz", a=a, b=b, step=step)
        probs[np.arange(n), y[:n]] -= 1
        grad = (probs[:n]@head.T)/n
        grad -= norm[:n]*(grad*norm[:n]).mean(1, keepdims=True)
        grad /= np.sqrt((z[:n]**2).mean(1, keepdims=True)+1e-6)
        grads = (h[:n].T@(grad@b.T), (h[:n]@a).T@grad)
        for param, g, (u,v) in zip((a,b), grads, moments):
            u[:] = 0.9*u + 0.1*g
            v[:] = 0.999*v + 0.001*g*g
            param -= 0.003*(u/(1-0.9**(step+1)))/(np.sqrt(v/(1-0.999**(step+1)))+1e-8)
    chosen = np.load("router.npz", allow_pickle=False)
    tuned = x[m:]+(h[m:]@chosen["a"])@chosen["b"]
    report = {"train":n, "dev":m-n, "epoch":int(chosen["step"]), "params":a.size+b.size,
              "baseline":score((rms(x[m:])@head).argmax(1), y[m:]),
              "lora":score((rms(tuned)@head).argmax(1), y[m:])}
    print("ROUTER", json.dumps(report))
    Path("router.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
