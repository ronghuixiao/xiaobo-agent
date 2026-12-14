"""Send due reminders without changing the completion state of user tasks."""
import logging
from datetime import datetime, timedelta

from src.memory.base import ConversationMessage


async def notify_due_tasks(tasks, now, send, sent, memory):
    for task in tasks:
        time_text = (task.get("time") or "").strip()
        if task["status"] != "pending" or not time_text:
            continue
        try:
            due = datetime.strptime(f"{task['date']} {time_text}", "%Y-%m-%d %H:%M")
        except ValueError:
            logging.warning("Invalid reminder time for task %s", task["id"])
            continue
        if not timedelta(0) <= now - due <= timedelta(minutes=30):
            continue
        key = ("reminder", task["id"], due)
        if key in sent:
            continue
        text = f"⏰ {time_text} 提醒：{task['title']}"
        if not await send(text):
            continue
        sent[key] = now.date()
        await memory.save_message(ConversationMessage(
            session_id="proactive", role="assistant", content=text, timestamp=now
        ))
