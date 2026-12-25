from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)
    database_url: str = "postgresql+psycopg://tomato:local@127.0.0.1:5432/tomato"
    environment: str = "local"
    eval_enabled: bool = False
    enable_model: bool = True
    jwt_secret: SecretStr | None = None
    jwt_issuer: str = "tomato"
    jwt_audience: str = "tomato-api"
    token_minutes: int = Field(120, ge=1)
    webhook_secret: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    support_model: str = "gemini-3.1-flash-lite"
    support_rate_limit_enabled: bool = True
    support_rate_limit_burst: int = Field(5, ge=1, le=10_000)
    support_rate_limit_refill_seconds: int = Field(10, ge=1, le=86_400)
    kitchen_minutes: int | None = Field(None, gt=0)
    pool_size: int = Field(24, ge=1)
    worker_pool_size: int = Field(16, ge=2)
