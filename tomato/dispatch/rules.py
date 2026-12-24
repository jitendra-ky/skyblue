from __future__ import annotations

from datetime import datetime

from tomato.riders.contracts import RiderAvailability
from tomato.shared.types import OfferDecision, Row


class OfferRules:
    def __init__(self, availability: RiderAvailability) -> None:
        self.availability = availability

    def eligible(self, facts: Row, now: datetime) -> bool:
        return (
            facts["status"] == "READY"
            and facts["enabled"]
            and facts["in_range"]
            and facts["online_epoch"] == facts["epoch"]
            and self.availability.is_online(facts, now)
            and self.availability.has_slot(facts)
            and not facts.get("assigned")
        )

    def decide(self, facts: Row, now: datetime) -> OfferDecision:
        if facts["state"] == "ACCEPTED" and facts["assigned_at"]:
            return OfferDecision.REPLAY
        if facts["state"] != "OPEN":
            return OfferDecision.CLOSED
        if now >= facts["expires_at"]:
            return OfferDecision.EXPIRED
        return OfferDecision.GRANT if self.eligible(facts, now) else OfferDecision.WITHDRAWN
