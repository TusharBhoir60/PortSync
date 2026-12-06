from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Event

import paho.mqtt.client as mqtt
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.models import Resource
from app.realtime.contracts import ResourceStateEvent
from app.realtime.publisher import publish_resource_state_event
from app.telemetry.ingest import TelemetryRejected, ingest_message, parse_message

logger = logging.getLogger("portsync.telemetry.worker")
TELEMETRY_SUBSCRIPTIONS: tuple[tuple[str, int], ...] = (
    ("portsync/v1/crane/+/vibration", 1),
    ("portsync/v1/crane/+/temperature", 1),
    ("portsync/v1/crane/+/current", 1),
    ("portsync/v1/truck/+/fuel", 1),
    ("portsync/v1/truck/+/location", 1),
    ("portsync/v1/gate/+/rfid", 1),
)


@dataclass
class SubscriptionState:
    ready: Event = field(default_factory=Event)
    pending: dict[int, tuple[tuple[str, int], ...]] = field(default_factory=dict)


def worker_is_ready(client: mqtt.Client) -> bool:
    """Return true only after every required filter receives sufficient SUBACK."""
    state = client.user_data_get()
    return isinstance(state, SubscriptionState) and state.ready.is_set()


def build_client() -> mqtt.Client:
    settings = get_settings()
    subscription_state = SubscriptionState()
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="portsync-telemetry-ingest",
        clean_session=False,
        protocol=mqtt.MQTTv311,
        manual_ack=True,
    )
    client.user_data_set(subscription_state)
    if settings.mqtt_username:
        password = settings.mqtt_password.get_secret_value() if settings.mqtt_password else None
        client.username_pw_set(settings.mqtt_username, password)
    if settings.mqtt_tls:
        client.tls_set()
    client.reconnect_delay_set(min_delay=1, max_delay=60)

    def on_connect(
        connected_client: mqtt.Client,
        _userdata: object,
        _flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None,
    ) -> None:
        subscription_state.ready.clear()
        subscription_state.pending.clear()
        if reason_code.is_failure:
            logger.error("MQTT telemetry worker connection rejected: %s", reason_code)
            return
        result, mid = connected_client.subscribe(list(TELEMETRY_SUBSCRIPTIONS))
        if result != mqtt.MQTT_ERR_SUCCESS or mid is None:
            logger.error("MQTT telemetry subscription request failed: result=%s", result)
            return
        subscription_state.pending[mid] = TELEMETRY_SUBSCRIPTIONS
        logger.info(
            "MQTT connected; requested %s telemetry subscriptions at QoS 1; awaiting SUBACK",
            len(TELEMETRY_SUBSCRIPTIONS),
        )

    def on_subscribe(
        _client: mqtt.Client,
        _userdata: object,
        mid: int,
        reason_codes: list[mqtt.ReasonCode],
        _properties: mqtt.Properties | None,
    ) -> None:
        requested = subscription_state.pending.pop(mid, None)
        if requested is None:
            logger.warning("Received SUBACK for unknown subscription request: mid=%s", mid)
            return
        if len(reason_codes) != len(requested):
            subscription_state.ready.clear()
            logger.error(
                "SUBACK subscription count mismatch: mid=%s requested=%s received=%s",
                mid,
                len(requested),
                len(reason_codes),
            )
            return

        rejected: list[str] = []
        for (topic_filter, required_qos), reason_code in zip(requested, reason_codes):
            granted_qos = reason_code.value
            if reason_code.is_failure:
                rejected.append(topic_filter)
                logger.error(
                    "MQTT subscription rejected: topic=%s reason=%s code=%s",
                    topic_filter,
                    reason_code,
                    granted_qos,
                )
            elif granted_qos < required_qos:
                rejected.append(topic_filter)
                logger.error(
                    "MQTT subscription granted insufficient QoS: topic=%s required=%s granted=%s",
                    topic_filter,
                    required_qos,
                    granted_qos,
                )
            else:
                logger.info(
                    "MQTT subscription accepted: topic=%s granted_qos=%s",
                    topic_filter,
                    granted_qos,
                )

        if rejected:
            subscription_state.ready.clear()
            logger.error(
                "MQTT telemetry worker is not ready; %s/%s subscriptions failed",
                len(rejected),
                len(requested),
            )
            return

        subscription_state.ready.set()
        logger.info("All %s required telemetry subscriptions confirmed; worker is ready", len(requested))

    def on_disconnect(
        _client: mqtt.Client,
        _userdata: object,
        _disconnect_flags: mqtt.DisconnectFlags,
        reason_code: mqtt.ReasonCode,
        _properties: mqtt.Properties | None,
    ) -> None:
        subscription_state.ready.clear()
        subscription_state.pending.clear()
        if reason_code.is_failure:
            logger.warning("MQTT telemetry worker disconnected; client will reconnect: %s", reason_code)
        else:
            logger.info("MQTT telemetry worker disconnected")

    def request_redelivery(message: mqtt.MQTTMessage, reason: str) -> None:
        logger.warning(
            "Telemetry delivery left unacknowledged; reconnecting for broker redelivery: "
            "topic=%s mid=%s qos=%s reason=%s",
            message.topic,
            message.mid,
            message.qos,
            reason,
        )
        client.disconnect()

    def acknowledge(message: mqtt.MQTTMessage) -> None:
        if message.qos < 1:
            # QoS 0 cannot be acknowledged. Refuse it rather than claim the
            # at-least-once processing guarantees used by this worker.
            logger.warning(
                "Telemetry message rejected: QoS 1 required; topic=%s mid=%s qos=%s",
                message.topic,
                message.mid,
                message.qos,
            )
            return
        result = client.ack(message.mid, message.qos)
        if result != mqtt.MQTT_ERR_SUCCESS:
            request_redelivery(message, f"ack failed with result {result}")

    def on_message(_client: mqtt.Client, _userdata: object, message: mqtt.MQTTMessage) -> None:
        if message.qos < 1:
            acknowledge(message)
            return
        try:
            event_to_publish: ResourceStateEvent | None = None
            with get_session_factory().begin() as session:
                parsed = parse_message(message.topic, bytes(message.payload))
                resource = session.scalar(
                    select(Resource)
                    .where(Resource.id == parsed["resource_id"])
                    .with_for_update()
                )
                previous_fuel = resource.fuel_pct if resource is not None else None
                result = ingest_message(session, message.topic, bytes(message.payload))
                if (
                    result == "accepted"
                    and resource is not None
                    and resource.fuel_pct != previous_fuel
                    and resource.fuel_pct is not None
                ):
                    event_to_publish = ResourceStateEvent.create(
                        resource_id=resource.id,
                        resource_type=resource.type,
                        version=resource.version,
                        state={"fuel_pct": float(resource.fuel_pct)},
                        ts=datetime.now(timezone.utc),
                    )
        except TelemetryRejected as exc:
            logger.warning(
                "Telemetry message permanently rejected and discarded: "
                "topic=%s mid=%s qos=%s reason=%s",
                message.topic,
                message.mid,
                message.qos,
                exc,
            )
            acknowledge(message)
        except Exception as exc:
            # Avoid logging exception strings/SQL parameters, which may contain
            # payload values such as RFID tags. The transaction context rolls
            # back; disconnecting lets the persistent broker session redeliver.
            logger.error(
                "Telemetry message persistence failed; delivery remains unacknowledged: "
                "topic=%s mid=%s qos=%s exception_type=%s",
                message.topic,
                message.mid,
                message.qos,
                type(exc).__name__,
            )
            client.disconnect()
        else:
            # Exiting sessionmaker.begin() commits before this ACK. If commit
            # failed, control reached the exception handler and no ACK occurs.
            if event_to_publish is not None:
                try:
                    publish_resource_state_event(event_to_publish)
                except Exception as exc:
                    # Even an unexpected publisher exception occurs after the
                    # authoritative commit and must not undo or mask it.
                    logger.warning(
                        "Resource-state notification failed after commit: "
                        "resource_id=%s version=%s exception_type=%s",
                        event_to_publish.data.resource_id,
                        event_to_publish.data.version,
                        type(exc).__name__,
                    )
            logger.info(
                "Telemetry message %s persisted/handled: topic=%s mid=%s qos=%s",
                result,
                message.topic,
                message.mid,
                message.qos,
            )
            acknowledge(message)

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    return client


def run_worker() -> None:
    settings = get_settings()
    if settings.evaluation_mvp:
        raise RuntimeError("Telemetry ingestion is disabled in the evaluation runtime")
    client = build_client()
    logger.info("Starting MQTT telemetry worker")
    while True:
        client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=60)
        result = client.loop_forever(retry_first_connection=True)
        logger.warning("MQTT telemetry network loop stopped; reconnecting: result=%s", result)
        time.sleep(1)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    run_worker()


if __name__ == "__main__":
    main()
