"""Small, shared checks for operational constraints already used by APIs."""


def dispatch_bay_type_is_compatible(mode: str, bay_type: str | None) -> bool:
    """A supplied rail dispatch bay must be a RAIL_BAY; ROAD rules are unspecified."""
    return mode != "RAIL" or bay_type is None or bay_type == "RAIL_BAY"


def yard_capacity_allows_assignments(*, occupied: int, capacity: int, additions: int = 1) -> bool:
    """Check the existing persisted capacity counter against proposed additions."""
    return occupied + additions <= capacity
