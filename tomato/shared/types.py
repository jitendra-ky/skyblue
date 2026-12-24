from dataclasses import dataclass
from enum import StrEnum
from typing import Any

# Repository rows include PostgreSQL timestamps, numbers and structured evidence.
type Row = dict[str, Any]


class Role(StrEnum):
    CUSTOMER = "CUSTOMER"
    RESTAURANT = "RESTAURANT"
    RIDER = "RIDER"
    ADMIN = "ADMIN"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    PICKED_UP = "PICKED_UP"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class PaymentOutcome(StrEnum):
    UNKNOWN_ORDER = "UNKNOWN_ORDER"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
    LATE = "LATE"
    EXTRA = "EXTRA"
    APPLIED = "APPLIED"


class OfferDecision(StrEnum):
    REPLAY = "REPLAY"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"
    GRANT = "GRANT"
    WITHDRAWN = "WITHDRAWN"


@dataclass(frozen=True, slots=True)
class GeoPoint:
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class PlaceOrderCommand:
    restaurant_id: int
    key: str
    items: list[Row]
    dropoff: GeoPoint


@dataclass(frozen=True, slots=True)
class Quote:
    total_minor: int
    items: list[Row]
