from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from src import lite
from src.llm.base import ChatResponse


def test_clean_start_and_stream(tmp_path, monkeypatch):
    path = tmp_path / "blank" / "memory.db"
    monkeypatch.setenv("XIAOBO_DB", str(path))
    monkeypatch.setenv("XIAOBO_PROVIDER", "ollama")
    llm = AsyncMock()

    async def chunks(*args, **kwargs):
        yield "已收到"

    llm.stream_chat = chunks
    llm.chat.return_value = ChatResponse(content="{}")
    monkeypatch.setattr(lite, "create_llm_provider", lambda _: llm)
    with TestClient(lite.app, base_url="http://127.0.0.1") as client:
        assert path.exists()
        assert client.get("/health").json()["app"] == "ready"
        assert client.get("/chat").status_code == 200
        assert client.get("/api/chat/history?session_id=demo").json() == {"messages": []}
        assert client.get("/api/chat/history", headers={"host": "other.example"}).status_code == 400
        response = client.post("/api/chat/stream", json={"message": "今日任务：读书", "session_id": "demo"})
        assert '"done"' in response.text
        result = client.post("/api/chat", json={"message": "/反馈 太长", "session_id": "demo"})
        assert "观察中" in result.json()["reply"]
        assert len(client.get("/api/chat/history?session_id=demo").json()["messages"]) == 2
        llm.embed.assert_not_called()
    llm.close.assert_awaited_once()


def test_cloud_requires_explicit_credentials(monkeypatch):
    monkeypatch.setenv("XIAOBO_PROVIDER", "openai")
    monkeypatch.delenv("XIAOBO_API_KEY", raising=False)
    with pytest.raises(ValueError):
        lite.configuration()
