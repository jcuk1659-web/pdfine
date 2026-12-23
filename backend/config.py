"""Application settings from the environment."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_base_url: str = "https://api.deepseek.com"
    openai_model: str = "deepseek-chat"
    deepseek_api_key: str = ""
    deepseek_base_url: str = ""
    deepseek_model: str = ""
    source_lang: str = "auto"
    target_lang: str = "ru"
    pdf_font_path: str = ""
    pdf_font_bold_path: str = ""

    telegram_bot_token: str = ""
    public_base_url: str = "http://127.0.0.1:8000"
    web_app_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173"

    database_url: str = ""
    data_dir: str = ""
    guest_free_pages: int = 25
    telegram_bonus_pages: int = 2
    # When false, translations do not spend pages (for staging / testing).
    page_limits_enabled: bool = True
    cookie_name: str = "pdf_session"
    yookassa_shop_id: str = ""
    yookassa_secret_key: str = ""
    # Test shop payments have test=true. Keep true until the live shop is connected.
    yookassa_accept_test: bool = True

    @property
    def project_root(self) -> Path:
        return _PROJECT_ROOT

    @property
    def resolved_data_dir(self) -> Path:
        path = Path(self.data_dir) if self.data_dir else _PROJECT_ROOT / "backend" / "data"
        return path if path.is_absolute() else _PROJECT_ROOT / path

    @property
    def resolved_database_url(self) -> str:
        if self.database_url.strip():
            return self.database_url.strip()
        db_path = (self.resolved_data_dir / "app.db").as_posix()
        return f"sqlite+aiosqlite:///{db_path}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def api_key(self) -> str:
        return (self.openai_api_key or self.deepseek_api_key).strip()

    @property
    def yookassa_enabled(self) -> bool:
        return bool(self.yookassa_shop_id.strip() and self.yookassa_secret_key.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
