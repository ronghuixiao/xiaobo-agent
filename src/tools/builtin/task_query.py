"""Read tasks from the database bound by the application."""
from datetime import date, timedelta

from ..base import BaseTool, ToolParameter, ToolResult


class TaskQueryTool(BaseTool):
    name = "query_tasks"
    description = "按天查询本人待办及完成情况。仅查询，不创建、修改或发送提醒。"
    parameters = [
        ToolParameter(name="day", type="string", required=False, default="today",
                      description="today、tomorrow 或 YYYY-MM-DD"),
        ToolParameter(name="status", type="string", required=False, default="pending",
                      description="pending 未完成、done 已完成、all 全部"),
    ]

    def __init__(self, memory, today=date.today):
        self._memory = memory
        self._today = today

    async def execute(self, day="today", status="pending", **extra):
        if extra or status not in ("pending", "done", "all"):
            return ToolResult(success=False, error="仅支持 day 和 status，状态需为 pending、done 或 all")
        if day in ("today", "tomorrow"):
            day = (self._today() + timedelta(days=int(day == "tomorrow"))).isoformat()
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except (ValueError, TypeError):
            return ToolResult(success=False, error="日期需为 today、tomorrow 或有效的 YYYY-MM-DD")

        rows = await self._memory.get_tasks_for_date(day, task_type="user")
        matches = [row for row in rows if status == "all" or row["status"] == status]
        items = [{"title": row["title"][:160], "time": row["time"], "status": row["status"]}
                 for row in matches[:20]]
        return ToolResult(success=True, data={
            "day": day, "status": status, "total": len(matches), "items": items,
            "truncated": len(matches) > len(items) or any(len(r["title"]) > 160 for r in matches[:20]),
        })
