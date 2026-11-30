# 2.5D digital twin

An isometric SVG view inside React.

## Elements

Sea and ships, berths B1–B4, cranes C1–C4, yard blocks, warehouse, truck paths, gate and rail bays.

## Interaction

| Select | Show |
| --- | --- |
| Ship | Visit details and status |
| Berth | Occupancy |
| Crane | Health, readings, assignments |
| Truck | Location, fuel, job |
| Container | Location and history |

## Rules

- Draw only from API and WebSocket state, using database IDs.
- Alerts appear on the affected resource.
- Status uses text or an icon as well as colour.
- Label synthetic and stale data.
- Keep layout coordinates in one configuration file.
- Map GPS to screen positions separately from drawing; use mock paths indoors.
- On disconnect, show the last update time, then reload on reconnect.

## Current schematic frontend state

- The terminal view keeps stable schematic IDs and SVG layout coordinates. It is not georeferenced; backend `position` does not place equipment on the map.
- Selecting a schematic crane or truck opens a non-modal detail panel. The panel derives crane berth relationships and layout origins from the shared schematic geometry configuration.
- Resource records are bound explicitly by ID and expected type: `CRANE-01`–`CRANE-04` map to backend `C1`–`C4`; `TRUCK-01`–`TRUCK-16` map to `T01`–`T16`. The API seed uses these backend IDs. Missing, duplicate, and type-mismatched records are represented separately; no order-based substitution is used.
- Status, nullable `health_pct` / `fuel_pct`, and resource version start from the fetched `GET /api/resources` page. Authenticated versioned `resource.updated` events merge only changed fields into the mapped resource; event provenance is not provided, and raw telemetry is not displayed. The Operations Center passes its existing page-one query to the map, which preserves manual refresh without polling.
- The resource list is requested with page size 100, the API maximum. If pagination metadata says page one is incomplete, the map labels the snapshot incomplete and leaves unresolved equipment unmapped; exact records present on that page remain individually usable. Failed refreshes retain and label the previous successful snapshot.
- Backend `position` is not used as layout geometry. Its schema is generic JSON and has no documented coordinate system; the seed's values are synthetic. When non-null, the detail panel omits the raw position and explains why. Schematic layout coordinates are labelled separately and are never presented as GPS.
- The resource event connection shows Connecting, Live, Reconnecting, or Disconnected. After reconnect, the frontend refreshes the authoritative REST snapshot before resuming buffered event application. If synchronization fails, the connection is not labelled Live. Events are transient notifications; no assignments, movement, or telemetry timestamps are inferred.
- Escape and the close control clear selection and return focus to the control that opened it. The panel appears beside the map on wide screens and below it on narrower screens.
- The view controls use a fixed 1×–3× range in 0.25× button increments. Modified wheel input zooms around the pointer; pointer dragging pans within bounds; two-pointer gestures use the same bounded zoom model. The logical viewBox remains `0 0 1200 720`.
