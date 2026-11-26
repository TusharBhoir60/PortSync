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
