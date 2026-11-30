# Operational validation foundation

`POST /api/operations/validate` is a bounded, authenticated, read-only preview service. It checks references and proposed yard assignments, resource reservations, and dispatch bay selections using persisted PostgreSQL state. It does not create reservations, adjust occupancy, write audit events, or approve a plan.

The response distinguishes `VALID`, `INVALID`, and `INDETERMINATE`. `valid: null` and `INDETERMINATE` mean there is no known violation among assessed rules but one or more applicable rules cannot yet be evaluated from an approved contract. Callers must not treat this as plan approval.

Implemented checks reuse existing database and API rules: resource `AVAILABLE` state, entity references, terminal visit/job reservation owners, active reservation overlap using half-open time ranges, proposed interval overlap, yard occupancy-counter consistency and capacity, and the existing RAIL dispatch bay type requirement. Each request is limited to 100 total items.

Not yet enforceable: job dependencies and sequencing, job/resource compatibility, and complete release/deadline feasibility; yard slot/container compatibility; compatibility pair direction and limits; visit/resource type pairing, ETA/ATA/departure scheduling windows and berth durations; ROAD bay requirements; duration-based dispatch bay occupancy; telemetry freshness thresholds and health/fuel cutoffs. No default compatibility, time or freshness values are inferred.
