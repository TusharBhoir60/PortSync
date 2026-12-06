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
    evaluator_access: bool = False
    evaluator_allowed_origins: list[str] = Field(default_factory=list)
    evaluator_render_postgres_host: str | None = None
    evaluator_render_redis_host: str | None = None
    evaluator_neon_postgres_host: str | None = None
    evaluator_upstash_redis_host: str | None = None
    evaluator_session_ttl_seconds: int = Field(default=1800, ge=60, le=3600)
    academic_proposal_ttl_seconds: int = Field(default=600, ge=1, le=3600)
    demo_instance_id: UUID | None = None
    auth_secret: SecretStr = SecretStr("local-development-only")
    database_url: str = "postgresql+psycopg://portsync:portsync-local@localhost:5432/portsync"
    redis_url: str = "redis://localhost:6379/0"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
    mqtt_tls: bool = False
    mqtt_ca_file: str | None = None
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
    def hosted_evaluator(self) -> bool:
        return any(host is not None for host in (
            self.evaluator_render_postgres_host, self.evaluator_render_redis_host,
            self.evaluator_neon_postgres_host, self.evaluator_upstash_redis_host,
        ))

    @model_validator(mode="after")
    def validate_environment(self) -> "Settings":
        if self.academic_demo != (self.app_env == "academic-demo"):
            raise ValueError("ACADEMIC_DEMO requires the dedicated academic-demo environment")
        if self.evaluator_access and not self.academic_demo:
            raise ValueError("Evaluator access requires the isolated academic environment")
        if any(not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", origin)
               for origin in self.evaluator_allowed_origins):
            raise ValueError("Evaluator origins must be exact HTTPS origins")
        render = self.evaluator_render_postgres_host is not None or self.evaluator_render_redis_host is not None
        external = self.evaluator_neon_postgres_host is not None or self.evaluator_upstash_redis_host is not None
        if render and external:
            raise ValueError("Configure a single evaluator hosting mode")
        if self.hosted_evaluator and not self.evaluator_access:
            raise ValueError("Managed academic services require read-only evaluator mode")
        if self.academic_demo:
            url = make_url(self.database_url)
            if (
                self.demo_instance_id is None
                or url.drivername != "postgresql+psycopg"
                or (url.database, url.username) != ("portsync_academic", "academic_app")
            ):
                raise ValueError("Invalid isolated academic database configuration")
            if self.hosted_evaluator:
                redis = make_url(self.redis_url)
                if external:
                    postgres_host = self.evaluator_neon_postgres_host
                    redis_host = self.evaluator_upstash_redis_host
                    if not (
                        re.fullmatch(r"ep-(?![a-z0-9-]*-pooler\.)[a-z0-9-]+\.[a-z0-9-]+\.(?:aws|azure)\.neon\.tech", postgres_host or "")
                        and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*\.upstash\.io", redis_host or "")
                    ):
                        raise ValueError("Configure exact direct Neon and Upstash hostnames")
                    postgres_query = {"sslmode": "verify-full", "sslrootcert": "/etc/ssl/certs/ca-certificates.crt"}
                    redis_query = {"ssl_cert_reqs": "required", "ssl_check_hostname": "true"}
                    redis_driver = "rediss"
                else:
                    postgres_host = self.evaluator_render_postgres_host
                    redis_host = self.evaluator_render_redis_host
                    if not (
                        re.fullmatch(r"dpg-[a-z0-9]+(?:-[a-z0-9]+)*", postgres_host or "")
                        and re.fullmatch(r"red-[a-z0-9]+(?:-[a-z0-9]+)*", redis_host or "")
                    ):
                        raise ValueError("Configure exact Render private hostnames")
                    postgres_query = {"sslmode": "require"}
                    redis_query = {}
                    redis_driver = "redis"
                if not (
                    url.host == postgres_host and url.port in (None, 5432)
                    and url.password and url.query == postgres_query
                ):
                    raise ValueError("Invalid managed evaluator PostgreSQL target")
                if not (
                    redis.host == redis_host and redis.port == 6379
                    and redis.drivername == redis_driver and redis.username == "default" and redis.password
                    and redis.database in (None, "", "0") and redis.query == redis_query
                ):
                    raise ValueError("Invalid managed evaluator Key Value target")
                if not (
                    re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z0-9-]+", self.mqtt_host)
                    and self.mqtt_port == 8883 and self.mqtt_tls and self.mqtt_username
                    and self.mqtt_password and self.mqtt_password.get_secret_value()
                ):
                    raise ValueError("Managed evaluator MQTT requires authenticated TLS")
            elif (
                (url.host, url.port) != ("postgres", 5432) or url.query
                or self.redis_url != "redis://redis:6379/0"
                or (self.mqtt_host, self.mqtt_port) != ("mosquitto", 1883)
            ):
                raise ValueError("Invalid isolated academic service configuration")
        if self.app_env.strip().lower() in {"production", "prod", "academic-demo"}:
            if self.auth_secret.get_secret_value() in {"local-development-only", "replace-with-a-random-local-secret"} or len(self.auth_secret.get_secret_value()) < 32:
                raise ValueError("AUTH_SECRET must be configured with at least 32 characters in production or academic demo mode")
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False, hide_input_in_errors=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
