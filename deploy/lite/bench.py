"""Cloud smoke tests and synthetic retrieval benchmark. No real account data."""
import asyncio
import json
import os
import resource
import statistics
import tempfile
import time

from fastapi.testclient import TestClient
from src.lite import app

# Stored utterance, keyword query, paraphrase. Exactly one relevant ID per query.
ITEMS = [
    ("我骑自行车上班","自行车上班","平时通勤靠什么交通工具"),
    ("我最喜欢的水果是芒果","喜欢什么水果","我钟爱哪种热带果实"),
    ("猫咪的名字叫布丁","猫咪名字","家里养的小动物叫什么"),
    ("我的毕业论文研究图神经网络","毕业论文研究","学位课题方向是什么"),
    ("周三下午去口腔医院洗牙","周三洗牙","什么时候预约了牙医"),
    ("我想去杭州找工作","杭州工作","求职首选哪个城市"),
    ("我的跑鞋是浅蓝色的","跑鞋颜色","运动时脚上穿的是什么颜色"),
    ("学习英语靠听播客","英语播客","怎么练习外语听力"),
    ("我对虾过敏","虾过敏","哪些海鲜不能吃"),
    ("春节准备去哈尔滨看冰雕","春节冰雕","过年旅行的目的地在哪"),
    ("周一早上去银行办理新卡","银行新卡","哪天要去办金融业务"),
    ("宿舍钥匙放在书包夹层","宿舍钥匙","开门用的东西收在哪里"),
    ("妹妹生日是六月十日","妹妹生日","家里的小妹哪天过生"),
    ("我家乡在云南大理","云南家乡","我老家是哪里的"),
    ("我常用番茄钟保持专注","番茄钟","提高注意力有什么方法"),
    ("数据库用的是SQLite","SQLite数据库","数据持久化选了哪种技术"),
    ("最爱看悬疑电影","悬疑电影","我钟意哪类影片"),
    ("手机快没电时要找充电宝","手机没电","什么东西能临时给移动设备补充电量"),
    ("我的眼镜放在床头柜","床头眼镜","矫正近视的物品搁哪了"),
    ("晚上十点半准备睡觉","晚上睡觉","打算几点就寝"),
]


async def retrieval(handler):
    mem = handler.memory.managed
    docs = {str(i): item[0] for i,item in enumerate(ITEMS)}
    enc = mem.encoder
    assert enc is not None
    summary = {}
    for mode in ("bm25","hybrid"):
        mem.encoder = enc if mode == "hybrid" else None
        for kind in (1,2):
            ranks, ms = [], []
            for i,item in enumerate(ITEMS):
                start = time.perf_counter()
                hits, actual = await mem.rank(item[kind], docs)
                ms.append(round((time.perf_counter()-start)*1000,2))
                assert actual == mode, actual
                ranks.append(hits.index(str(i))+1 if str(i) in hits else 0)
            summary[mode+str(kind)] = dict(at1=ranks.count(1),at5=sum(bool(r) for r in ranks),
                mrr5=round(sum(1/r if r else 0 for r in ranks)/len(ranks),4),
                median_ms=statistics.median(ms), max_ms=max(ms), ranks=ranks)
    print("RETRIEVAL",json.dumps(summary),flush=True)
    from src.memory.base import ConversationMessage
    await handler.memory.save_message(ConversationMessage(
        role="user", session_id="old", content="登山装备放在绿色储物柜"))
    result = await handler._get_related_memories("登山装备放到哪里了")
    assert "绿色储物柜" in result
    print("CONTEXT_OK",flush=True)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(XIAOBO_DB=tmp+"/test.db", XIAOBAI_ACCOUNTS="xiaobo beta",
                          XIAOBO_PROVIDER="ollama")
        with TestClient(app, base_url="http://127.0.0.1") as client:
            client.portal.call(retrieval,app.state.accounts["xiaobo"][0])

            def send(msg, user="xiaobo"):
                res = client.post("/api/chat/stream",headers={"X-Xiaobai-User":user},
                    json={"session_id":"shared","message":msg})
                res.raise_for_status()
                events = [json.loads(x[6:]) for x in res.text.splitlines() if x.startswith("data: ")]
                assert events[-1]["type"] == "done"
                return "".join(x.get("content","") for x in events)

            assert "绿色储物柜" in send("/回忆 登山装备")
            assert "绿色储物柜" not in send("/回忆 登山装备", "beta")
            assert "更新" in send("/记住 饮品=红茶")
            assert "红茶" in send("/记忆") and "红茶" not in send("/记忆","beta")
            assert "停用" in send("/忘记 饮品")
            assert "红茶" not in send("/记忆")
            assert "新增 2" in send("今日任务：散步，练琴")
            assert "重复" in send("今日任务：散步，练琴")
            assert "散步" not in send("今日待办","beta")
            assert "已完成" in send("完成：散步")
            assert "散步" not in send("今日待办")
            assert "已恢复" in send("恢复待办：散步")
            assert "新增 1" in send("明日待办：喝茶")
            assert "喝茶" not in send("今日待办")
            assert "喝茶" in send("明日待办")
            assert "算式没算出来" in send("计算 1/0")
            assert "tool_error" in send("/轨迹")
            assert "观察中" in send("/反馈 太长")
            assert "重复" in send("/反馈 太长")
            assert "星期" in send("现在几点")
            assert "已生效" in send("/反馈 太长")
            assert "已生效" not in send("/进化","beta")
            assert "观察中" in send("/撤回反馈")
            print("SSE_CHECKS_OK",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,flush=True)
            print("LIVE_RECALL", "绿色储物柜" in send("根据之前记录，我的登山装备放在哪？只说存放地点。"),flush=True)


if __name__ == "__main__":
    main()
