from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class VerifiedPaymentEvent:
    event_id: str
    order_id: int
    amount: int
    signed_at: datetime
