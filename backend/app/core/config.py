from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "PortSync API"
    app_env: str = "development"
    auth_secret: SecretStr = SecretStr("local-development-only")
    database_url: str = "postgresql+psycopg://portsync:portsync-local@localhost:5432/portsync"
    redis_url: str = "redis://localhost:6379/0"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
    mqtt_tls: bool = False
    mqtt_connect_timeout_seconds: float = 2.0
    access_token_ttl_seconds: int = 3600
    registration_ip_limit: int = Field(default=10, ge=1, le=1000)
    registration_email_limit: int = Field(default=3, ge=1, le=100)
    registration_rate_window_seconds: int = Field(default=3600, ge=60, le=86400)
    login_ip_limit: int = Field(default=30, ge=1, le=1000)
    login_email_limit: int = Field(default=10, ge=1, le=100)
    login_rate_window_seconds: int = Field(default=900, ge=60, le=86400)
    auth_rate_limit_redis_max_connections: int = Field(default=32, ge=1, le=256)

    @model_validator(mode="after")
    def production_secret_required(self) -> "Settings":
        if self.app_env.strip().lower() in {"production", "prod"}:
            if self.auth_secret.get_secret_value() in {"local-development-only", "replace-with-a-random-local-secret"} or len(self.auth_secret.get_secret_value()) < 32:
                raise ValueError("AUTH_SECRET must be configured with at least 32 characters in production")
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
