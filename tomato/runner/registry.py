from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from tomato.shared.types import Row

# The suffix fields also make superseded timers independently addressable.
SPECS = {
    "FindRider": ("DISPATCH", "search", ()),
    "WakeNearby": ("DISPATCH", "available", ()),
    "CheckPayment": ("DEADLINES", "unpaid", ()),
    "CheckRestaurant": ("DEADLINES", "accept", ("receipt_id",)),
    "ExpireOffer": ("DEADLINES", "expire-offer", ("offer_id",)),
    "CheckPresence": ("DEADLINES", "presence", ("position_revision", "epoch")),
    "CheckFreshness": ("DEADLINES", "fresh", ("offer_id", "position_revision", "age")),
    "CheckPickup": ("DEADLINES", "pickup", ("offer_id",)),
    "CheckDispatchWait": ("DEADLINES", "waiting", ()),
    "RefreshEta": ("ETA", "eta", ()),
    "AssessDelay": ("OPERATIONS", "assess", ()),
}
QUEUES = ("DISPATCH", "DEADLINES", "ETA", "OPERATIONS")
RIDER_JOBS = {"WakeNearby", "CheckPresence"}


@dataclass(frozen=True)
class Job:
    kind: str
    target: int
    due: datetime | None
    inputs: dict[str, int]

    def row(self) -> Row:
        queue, prefix, fields = SPECS[self.kind]
        if set(self.inputs) != set(fields) or any(
            type(v) is not int or v <= 0 for v in (self.target, *self.inputs.values())
        ):
            raise ValueError("invalid job payload")
        if self.kind == "CheckFreshness" and self.inputs["age"] not in (15, 60):
            raise ValueError("invalid threshold")
        parts = [prefix, self.target, *(self.inputs[f] for f in fields)]
        if self.kind in {"CheckRestaurant", "ExpireOffer", "CheckPickup"}:
            parts.pop(1)
        if self.kind == "CheckPresence":
            parts.pop()
        rider = self.kind in RIDER_JOBS
        return dict(
            kind=self.kind,
            queue=queue,
            work_key="/".join(map(str, parts)),
            order_id=None if rider else self.target,
            rider_id=self.target if rider else None,
            due_at=self.due,
            inputs=self.inputs,
        )


def validate(claim: Row) -> None:
    job = Job(
        claim["kind"], claim["order_id"] or claim["rider_id"], claim["due_at"], claim["inputs"]
    )
    if any(claim[k] != v for k, v in job.row().items()):
        raise ValueError("inconsistent job")
