from threading import Event
from uuid import uuid4

import paho.mqtt.client as mqtt
import redis
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_engine


def check_database() -> None:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))


def check_redis() -> None:
    client = redis.Redis.from_url(
        get_settings().redis_url,
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=True,
    )
    try:
        client.ping()
    finally:
        client.close()


def check_mqtt() -> None:
    settings = get_settings()
    connected = Event()
    failure: list[str] = []

    def on_connect(
        client: mqtt.Client,
        userdata: object,
        flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: mqtt.Properties | None,
    ) -> None:
        if reason_code.is_failure:
            failure.append(str(reason_code))
        else:
            connected.set()

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"ps-health-{uuid4().hex[:12]}",
        protocol=mqtt.MQTTv311,
    )
    client.on_connect = on_connect
    if settings.mqtt_username:
        password = settings.mqtt_password.get_secret_value() if settings.mqtt_password else None
        client.username_pw_set(settings.mqtt_username, password)
    if settings.mqtt_tls:
        client.tls_set(ca_certs=settings.mqtt_ca_file)

    try:
        client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=5)
        client.loop_start()
        if not connected.wait(settings.mqtt_connect_timeout_seconds):
            reason = failure[0] if failure else "connection timed out"
            raise ConnectionError(reason)
    finally:
        if client.is_connected():
            client.disconnect()
        client.loop_stop()
