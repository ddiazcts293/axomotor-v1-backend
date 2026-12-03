from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    TELEGRAM_BOT_API_HOST: str = "http://127.0.0.1:8000"
    TELEGRAM_BOT_MCP_SERVER_HOST: str #= "http://127.0.0.1:8765/mcp"
    TELEGRAM_BOT_API_KEY: str
    AGENT_MODEL: str
    AGENT_OPENROUTER_API_KEY: str
    X_BOT_API_KEY: str

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
