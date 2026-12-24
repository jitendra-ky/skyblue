from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
)

from tomato.shared.types import OrderStatus, PaymentOutcome, Row


def decimal_id(value: object) -> int:
    if (
        type(value) not in (int, str)
        or not str(value).isascii()
        or not str(value).isdecimal()
        or len(str(value)) > 19
    ):
        raise ValueError("expected a positive decimal ID")
    return int(str(value))


PublicId = Annotated[int, BeforeValidator(decimal_id), Field(gt=0, lt=2**63)]
Latitude = Annotated[float, Field(strict=True, ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(strict=True, ge=-180, le=180, allow_inf_nan=False)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]
Count = Annotated[StrictInt, Field(ge=0, le=1000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(Input):
    lat: Latitude
    lng: Longitude


class Location(Point):
    captured_at: AwareDatetime | None = None
    source_session: Text | None = None
    source_sequence: Annotated[StrictInt, Field(ge=0, lt=2**63)] | None = None


class Line(Input):
    menu_item_id: PublicId
    quantity: Annotated[StrictInt, Field(gt=0, lt=2**31)]


class Basket(Input):
    restaurant_id: PublicId
    items: list[Line] = Field(min_length=1, max_length=1000)
    dropoff: Point


class Change(Input):
    status: OrderStatus
    reason: Text | None = None


class Evaluation(Input):
    riders: Count
    restaurants: Count
    customers: Count
    near: Point
    rider_capacity: Annotated[StrictInt, Field(ge=1, le=1000)]


class Question(Input):
    order_id: PublicId
    question: Text


class OrderReceipt(BaseModel):
    id: str
    status: OrderStatus
    total: int


class ErrorDetails(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetails


class ActorReceipt(BaseModel):
    id: str
    token: str


class RiderReceipt(ActorReceipt):
    capacity: int


class Profiles(BaseModel):
    customers: list[ActorReceipt]
    riders: list[RiderReceipt]
    restaurants: list[ActorReceipt]


class LocationReceipt(BaseModel):
    accepted: bool
    revision: int


class Invitation(BaseModel):
    offer_id: str
    order_id: str


class Inbox(BaseModel):
    offers: list[Invitation]


class AssignmentReceipt(Invitation):
    assigned_at: AwareDatetime


class PaymentReceipt(BaseModel):
    outcome: PaymentOutcome


class SupportAnswer(BaseModel):
    order_id: str
    status: OrderStatus
    as_of: AwareDatetime
    eta: AwareDatetime | None
    answer: str


class PurchasedItem(BaseModel):
    menu_item_id: str
    item_name: str
    quantity: int
    unit_price_minor: int


class Position(Point):
    age_seconds: int
    observed_at: AwareDatetime
    time_source: Literal["RECEIPT", "OBSERVATION"]


class OrderDetails(OrderReceipt):
    """Unset fields stay absent according to the caller's role. Explicit nulls clear live data."""

    revision: int
    currency: str
    paid: bool
    progress: str | None = None
    as_of: AwareDatetime | None = None
    items: list[PurchasedItem] | None = None
    pickup: Point | None = None
    dropoff: Point | None = None
    position: Position | None = None
    freshness: Literal["FRESH", "LAST_KNOWN", "UNAVAILABLE"] | None = None
    eta: AwareDatetime | None = None
    estimated_at: AwareDatetime | None = None
    eta_unavailable_reason: str | None = None
    history: list[Row] | None = None
    payments: list[Row] | None = None
    dispatch: list[Row] | None = None
    delays: list[Row] | None = None
