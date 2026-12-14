"""Single-owner, loopback-only chat service. Does not load the daemon configuration."""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from config.settings import Settings
from src.api.chat import create_chat_router, init_chat
from src.companion.handler import ConversationHandler
from src.companion.task_manager import TaskManager
from src.llm.factory import create_llm_provider
from src.memory.database import MemoryDatabase
from src.tools.builtin import build_registry


def configuration():
    settings = Settings()
    settings.memory.db_path = os.environ.get("XIAOBO_DB", "~/.xiaobo-lite/memory.db")
    settings.companion.user_name = os.environ.get("XIAOBO_NAME", "你")
    settings.llm.provider = os.environ.get("XIAOBO_PROVIDER", "ollama")
    if settings.llm.provider == "openai":
        cloud = settings.llm.openai
        cloud.api_key = os.environ.get("XIAOBO_API_KEY", "")
        cloud.model = os.environ.get("XIAOBO_MODEL", "")
        cloud.base_url = os.environ.get("XIAOBO_BASE_URL", "")
        if not cloud.api_key or not cloud.model or not cloud.base_url.startswith("https://"):
            raise ValueError("请配置可信的 HTTPS 模型地址、模型名称和新密钥")
    elif settings.llm.provider == "ollama":
        settings.llm.ollama.base_url = "http://127.0.0.1:11434"
        settings.llm.ollama.model = os.environ.get("XIAOBO_MODEL", "qwen2.5:1.5b")
    else:
        raise ValueError("仅支持 ollama 或 openai")
    return settings


@asynccontextmanager
async def lifespan(app):
    settings = configuration()
    memory = MemoryDatabase(settings.memory.db_path)
    llm = create_llm_provider(settings.llm)
    try:
        await memory.initialize()
        handler = ConversationHandler(settings, llm, memory, build_registry(memory), lite=True)
        init_chat(handler, memory, TaskManager(memory).detect_task_list)
        yield
    finally:
        init_chat(None, None)
        await memory.close()
        await llm.close()


app = FastAPI(lifespan=lifespan, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.include_router(create_chat_router(auto_complete=False))


@app.get("/health")
async def health():
    return {"app": "ready", "model": "not_checked"}
