from functools import lru_cache

from pydantic import SecretStr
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

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
