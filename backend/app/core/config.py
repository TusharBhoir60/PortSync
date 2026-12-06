import re
from functools import lru_cache
from uuid import UUID

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    app_name: str = "PortSync API"
    app_env: str = "development"
    academic_demo: bool = False
    academic_proposal_ttl_seconds: int = Field(default=600, ge=1, le=3600)
    demo_instance_id: UUID | None = None
    evaluation_postgres_host: str | None = None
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

    @property
    def evaluation_mvp(self) -> bool:
        return self.app_env == "evaluation-mvp"

    @property
    def academic_inputs(self) -> bool:
        return self.academic_demo or self.evaluation_mvp

    @model_validator(mode="after")
    def validate_environment(self) -> "Settings":
        if self.academic_demo != (self.app_env == "academic-demo"):
            raise ValueError("ACADEMIC_DEMO requires the dedicated academic-demo environment")
        if self.evaluation_mvp != (self.evaluation_postgres_host is not None):
            raise ValueError("The evaluation PostgreSQL pin requires the dedicated evaluation runtime")
        if self.evaluation_mvp:
            url = make_url(self.database_url)
            if not (
                self.demo_instance_id is not None
                and re.fullmatch(r"dpg-[a-z0-9]+(?:-[a-z0-9]+)*", self.evaluation_postgres_host or "")
                and url.drivername == "postgresql+psycopg"
                and url.host == self.evaluation_postgres_host and url.port in (None, 5432)
                and url.database and url.username and url.password
                and url.query == {"sslmode": "require"}
            ):
                raise ValueError("Invalid isolated evaluation database configuration")
        if self.academic_demo:
            url = make_url(self.database_url)
            target = (url.host, url.port, url.database, url.username)
            if (
                self.demo_instance_id is None
                or url.drivername != "postgresql+psycopg"
                or target != ("postgres", 5432, "portsync_academic", "academic_app")
                or url.query
                or self.redis_url != "redis://redis:6379/0"
                or (self.mqtt_host, self.mqtt_port) != ("mosquitto", 1883)
            ):
                raise ValueError("Invalid isolated academic service configuration")
        if self.app_env.strip().lower() in {"production", "prod", "academic-demo", "evaluation-mvp"}:
            if self.auth_secret.get_secret_value() in {"local-development-only", "replace-with-a-random-local-secret"} or len(self.auth_secret.get_secret_value()) < 32:
                raise ValueError("AUTH_SECRET must be configured with at least 32 characters in production or academic demo mode")
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False, hide_input_in_errors=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
