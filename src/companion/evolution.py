"""Session-scoped policy adaptation from explicit, deduplicated feedback."""
from dataclasses import dataclass


RULES = {
    "先给结论": "先直接回答问题，再用简短的理由说明判断。",
    "太长": "通常先用一至三句答复。用户要求展开时再详细说明。",
    "少翻旧账": "用户没有主动问往事时，避免引用过去的对话和个人经历。",
    "少追问": "能直接回答就自然结束，只在缺少必要信息时追问。",
}
THRESHOLD = 2
REPAIR = {
    "tool_error": "上次工具参数可能不适用。先核对参数，不确定时请用户澄清，不编造工具结果。",
    "invalid": '只允许一个 JSON 对象，例如 {"tool":"query_tasks","args":{"day":"today"}}。不要添加额外字段。',
    "duplicate": "调用前检查本轮已成功的查询，已有相同结果就使用已有数据直接回答。",
    "budget": "先选择最有用的单项查询。问题包含太多任务时先向用户确认优先级。",
}
HELP = "针对上一条回复发送 /反馈 太长、/反馈 少翻旧账 、/反馈 先给结论 或 /反馈 少追问。两条不同回复收到同类反馈后生效。/撤回反馈 可撤回最近一次，/轨迹 查看上次工具调用。"


def is_control(text):
    if text.strip() in {"太长了，下次简短点", "以后少问我问题", "以后先给结论", "别总提以前的事"}:
        return True
    words = text.split(maxsplit=1)
    return bool(words) and words[0] in {"/反馈", "/进化", "/撤回反馈", "/轨迹"}


@dataclass(frozen=True)
class Policy:
    active: tuple
    repair: str = ""

    @property
    def prompt(self):
        hints = [RULES[kind] for kind in self.active]
        if self.repair:
            hints.append(REPAIR[self.repair])
        return ("\n\n## 本会话的反馈偏好（服从用户本次明确要求）\n" + "\n".join(hints)) if hints else ""

    def recall(self, text):
        explicit = any(k in text for k in (
            "记得", "回忆", "还记", "上次", "之前", "过去", "以前", "说过", "记忆", "喜欢什么",
        ))
        return "少翻旧账" not in self.active or explicit


async def policy_for(memory, session):
    counts = await memory.feedback_counts(session)
    # Only code-generated outcome codes may trigger a time-limited correction.
    # A successful tool turn clears the failure streak. Plain chat ages it out.
    recent = await memory.get_messages(session_id=session, limit=10)
    outcomes = []
    for msg in recent:
        if msg.role != "assistant":
            continue
        trace = msg.metadata.get("harness", {})
        if trace.get("stop") == "answer" and trace.get("steps"):
            break
        if trace.get("stop") in REPAIR:
            outcomes.append(trace["stop"])
    repair = next((code for code in outcomes if outcomes.count(code) >= 2), "")
    return Policy(tuple(k for k in RULES if counts.get(k, 0) >= THRESHOLD), repair)


async def control(memory, session, text):
    text = text.strip()
    text = {"太长了，下次简短点": "/反馈 太长", "以后少问我问题": "/反馈 少追问",
            "以后先给结论": "/反馈 先给结论", "别总提以前的事": "/反馈 少翻旧账"}.get(text, text)
    if text == "/撤回反馈":
        if not await memory.undo_feedback(session):
            return "当前会话没有可撤回的反馈。"
        prefix = "已撤回最近一次反馈。"
    elif text == "/进化":
        prefix = "当前会话的反馈"
    else:
        if text != "/轨迹" and text not in {"/反馈 " + k for k in RULES}:
            return HELP
        last = await memory.get_messages(session_id=session, limit=1)
        if not last or last[0].role != "assistant":
            return "请等小柏回复后再试。"
        trace = last[0].metadata.get("harness")
        if text == "/轨迹":
            if not trace:
                return "上一条回复没有工具执行记录。"
            steps = " → ".join(
                f"{s['tool']} ({s['status']}, {s['ms']} ms)" for s in trace["steps"]
            )
            return f"模型 {trace['model_rounds']} 轮 · {steps or '未调用工具'} · {trace['stop']}"
        kind = text.split()[1]
        if not await memory.add_feedback(session, last[0].id, kind):
            return "这条回复已记过同类反馈，不会重复计算。"
        prefix = "已记录本次反馈。"
    counts = await memory.feedback_counts(session)
    lines = [prefix]
    policy = await policy_for(memory, session)
    if policy.repair:
        lines.append("临时工具纠偏 · " + REPAIR[policy.repair])
    for kind in RULES:
        n = counts.get(kind, 0)
        if n:
            lines.append(f"{kind} · {n} 次 · " + ("已生效" if n >= THRESHOLD else "观察中"))
    return "\n".join(lines + [HELP])
