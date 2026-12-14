"""Compare routing on the same held-out sentences without executing any tool."""
import json
import os
from urllib.request import urlopen
import numpy as np
from src.memory.dense import Encoder
from .round2 import HOLDOUT, MORE
from .router_data import TRAIN, rows
from .train_router import score


def main():
    enc = Encoder(os.environ["XIAOBAI_BGE"])
    train = rows(TRAIN)+rows(MORE)
    test = rows(HOLDOUT)
    y = np.array([label for _,label in test])
    centers = np.stack([np.mean([enc.encode(t) for t,k in train if k==i],axis=0)
                        for i in range(6)])
    centers /= np.linalg.norm(centers,axis=1,keepdims=True)
    preds = [int((centers@enc.encode(t)).argmax()) for t,_ in test]
    print("BGE_CENTROID", json.dumps(score(np.array(preds),y)))
    system = ("将用户意图归类，仅输出一个字母。A算术计算 B时间日期 "
              "C查询日程任务 D查询个人记忆 E日常聊天 F信息不足需要澄清")
    records = []
    for text, label in test:
        body = {"model":"qwen2.5:1.5b", "stream":False,
                "messages":[{"role":"system","content":system},{"role":"user","content":text}],
                "options":{"seed":42,"temperature":0,"num_predict":6}}
        with urlopen("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(),timeout=60) as r:
            answer = json.load(r)["message"]["content"].strip()
        records.append("ABCDEF".index(answer) if len(answer)==1 and answer in "ABCDEF" else -1)
    pred = np.array(records)
    print("OLLAMA_FREE",json.dumps(dict(n=len(y), correct=int(sum(pred==y)),
          invalid=int(sum(pred<0)), false_calls=int(sum((y>=4)&(pred>=0)&(pred<4))), predictions=records)))


if __name__ == "__main__":
    main()
