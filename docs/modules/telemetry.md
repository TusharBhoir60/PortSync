# Telemetry and MQTT

Message format: [`telemetry.schema.json`](../../contracts/telemetry.schema.json). Topics: [API](../API.md#mqtt).

| Metric | Unit | Value |
| --- | --- | --- |
| vibration | `mm/s` (A) | Number |
| temperature | `degC` | Number |
| current | `A` | Number |
| fuel | `percent` | 0–100 |
| location | `wgs84` | `lat`, `lon` |
| rfid | `tag` | Text |

## Ingest

1. Check device credentials and topic permission at the broker.
2. Validate the schema and that the topic matches the allowed device and resource.
3. Reject synthetic messages in live mode.
4. Ignore duplicates by device ID, sequence and timestamp.
5. Store the reading. Update the latest value only if it is newer.
6. Recompute health or fuel status; change resource version only on a status change.

Reject timestamps more than 5 s in the future (A). Late replay is stored but does not replace newer values.

The independently runnable MQTT worker is `python -m app.telemetry.worker` from `backend/`. It subscribes at QoS 1 to crane vibration/temperature/current, truck fuel/location, and gate RFID topics. It uses Paho manual acknowledgements and a stable MQTT 3.1.1 persistent-session client ID. The worker is ready only after SUBACK confirms every required filter at QoS 1 or higher; a disconnect clears readiness and each reconnection must confirm subscriptions again. A valid or duplicate message is acknowledged only after its database transaction commits; a permanently invalid message is logged and then acknowledged; a transient persistence/commit failure is left unacknowledged and the worker reconnects to request broker redelivery. Publishers must send QoS 1; the worker rejects QoS 0 messages.

Redelivery requires the broker to retain the client's persistent session, subscription and unacknowledged QoS 1 message across disconnects. Local Mosquitto has `persistence true` and a mounted data volume. A production broker must enable durable session/message persistence and retain the session/queued-message state for this stable client ID; broker queue limits and expiry must not discard pending messages. This worker behavior has unit tests, but broker-level redelivery has not been verified against a running broker. Device/resource credential binding still depends on broker credentials and topic ACLs; no device registry or per-device binding table exists in the current schema.

## Crane health

Stress per input: `100 · clamp((x − normal) / (critical − normal), 0, 1)`.
Health: `100 − (0.5·V + 0.3·T + 0.2·I)`.

Calibration values are not yet known. The simulator may use clearly labelled demo values. For vibration, define how raw MPU6050 samples become the reported value before hardware use.

## Stale data (A)

No required reading for 10 s: alert and block new assignments.

## Synthetic publisher

Run `python -m app.telemetry.publisher --once --seed 42` from `backend/` to publish one explicitly synthetic set for four cranes and sixteen trucks. Omit `--once` for repeated demo cycles; `--interval-seconds` controls demo pacing. The current generator publishes crane vibration, temperature and current plus truck fuel. It omits truck location because no terminal coordinates are defined. Its seeded values and bounds are illustrative only; they are not calibrated limits or measured equipment data. The publisher refuses to start in production/live mode.
