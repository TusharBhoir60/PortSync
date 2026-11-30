# Real-time resource-state events

## Transport

Authenticated clients connect to `/api/ws/resource-state`. Browser clients send the existing bearer access token in the first WebSocket JSON frame:

```json
{"type":"authenticate","access_token":"<existing access token>"}
```

The access token is not part of the URL and is never logged. The server validates it with the same signature, expiry, database-user lookup, and active-account checks as REST authentication. Resource reads currently allow every active defined role (`ADMIN`, `PORT_OPERATOR`, `EQUIPMENT_OPERATOR`, `YARD_OPERATOR`, and `CUSTOMS_DISPATCH`); unknown roles are denied. Redis subscription is started only after authentication and role checks pass.

The server sends `connection.ready` after Redis confirms the channel subscription. If Redis becomes unavailable while the WebSocket remains connected, the server sends `connection.reconnecting` once for that outage and retries with bounded backoff. After Redis confirms a new subscription, the server sends another `connection.ready`; clients mark the stream live only after a REST resynchronization completes. Each connected client has its own Redis Pub/Sub subscription; disconnect cleanup closes its Pub/Sub and client. Pub/Sub messages are transient, unordered notifications: clients reload authoritative resource state through REST after reconnect or when they need a complete snapshot.

## Event format

Redis channel: `portsync:resource-state:v1`.

```json
{
  "type": "resource.updated",
  "schema_version": 1,
  "event_id": "UUID",
  "ts": "UTC ISO 8601 timestamp",
  "data": {
    "resource_id": "T01",
    "resource_type": "TRUCK",
    "version": 1,
    "state": {"fuel_pct": 72.5}
  }
}
```

`state` contains only changed, supported resource fields (`status`, `health_pct`, `fuel_pct`, or `position`); absent fields are omitted and an explicit `null` can represent a cleared value. The event `version` is the current PostgreSQL resource version. `event_id` supports client-side duplicate suppression. Events contain no credentials or internal database data.

The telemetry worker emits a resource-state event only when an accepted, newest fuel reading changes the stored fuel snapshot. Duplicate, late, invalid, and unchanged readings do not emit an event. The authenticated ADMIN resource-update API also emits an event for fields that actually changed. Both paths commit PostgreSQL before Redis publication. Redis publication failure is logged and does not roll back committed state or prevent MQTT acknowledgement. Redis Pub/Sub is best effort and has no persistence or replay guarantee; PostgreSQL remains authoritative.

## Scope and limitations

This foundation currently publishes telemetry-driven fuel snapshot changes and ADMIN resource updates. It does not calculate crane health, create alerts, broadcast other operational entity events, provide replay cursors, or guarantee delivery/order. The WebSocket endpoint uses one Redis subscription per connected client and has not been verified across multiple API processes or with a production Redis deployment.
