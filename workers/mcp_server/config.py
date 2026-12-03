from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    X_BOT_API_KEY: str
    MCP_API_HOST: str = "http://127.0.0.1:8000"
    MCP_SERVER_HOST: str = "127.0.0.1"
    MCP_SERVER_PORT: int = 8765
    MCP_REQUEST_TIMEOUT_SECONDS: float = 15.0

    # Carpeta compartida con el bot donde se dejan las evidencias antes de subirlas
    MCP_MEDIA_DIR: Optional[Path] = None
    MCP_MAX_FILE_MB: int = 5

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()