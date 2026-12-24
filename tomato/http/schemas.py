from typing import Annotated

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
)

from tomato.shared.types import OrderStatus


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
