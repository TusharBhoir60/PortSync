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

## Crane health

Stress per input: `100 · clamp((x − normal) / (critical − normal), 0, 1)`.
Health: `100 − (0.5·V + 0.3·T + 0.2·I)`.

Calibration values are not yet known. The simulator may use clearly labelled demo values. For vibration, define how raw MPU6050 samples become the reported value before hardware use.

## Stale data (A)

No required reading for 10 s: alert and block new assignments.

## Synthetic publisher

Seeded, covers 4 cranes and 16 trucks, and can inject faults, gaps, duplicates and delayed messages.
