from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Twiggy Genie"
    app_env: str = "development"
    database_url: str = f"sqlite:///{(BASE_DIR / 'dataset' / 'processed' / 'twiggy_genie.db').as_posix()}"

    jwt_secret_key: str = "twiggy-genie-dev-secret-key-change-in-prod"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440
    allow_test_token: bool = True

    confirmation_ttl_seconds: int = 300
    high_value_threshold_inr: int = 2000

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    backend_port: int = 8000
    mcp_port: int = 8001


settings = Settings()
