from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timedelta

from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Quote, Row


class PricingRules:
    def normalize_lines(self, lines: list[Row]) -> list[tuple[int, int]]:
        counts: Counter[int] = Counter()
        if not lines:
            raise Refusal(422, "EMPTY_BASKET")
        for line in lines:
            item, qty = line["menu_item_id"], line["quantity"]
            if (
                type(item) is not int
                or not 0 < item < 2**63
                or type(qty) is not int
                or qty <= 0
                or set(line) != {"menu_item_id", "quantity"}
            ):
                raise Refusal(422, "INVALID_LINE")
            counts[item] += qty
            if counts[item] >= 2**31:
                raise Refusal(422, "QUANTITY_OVERFLOW")
        return sorted(counts.items())

    def fingerprint(self, kitchen: int, lines: list[tuple[int, int]], point: Row) -> str:
        coords = []
        for field, limit in (("lat", 90), ("lng", 180)):
            v = point[field]
            if type(v) not in (float, int) or not math.isfinite(v) or abs(v) > limit:
                raise Refusal(422, "INVALID_DESTINATION")
            coords.append(float(v) or 0.0)
        return hashlib.sha256(json.dumps([kitchen, lines, coords]).encode()).hexdigest()

    def quote(self, kitchen: int, menu: dict[int, Row], lines: list[tuple[int, int]]) -> Quote:
        items = []
        total = 0
        for item, qty in lines:
            m = menu.get(item)
            if not m or m["restaurant_id"] != kitchen or not m["available"]:
                raise Refusal(422, "ITEM_UNAVAILABLE")
            price = m["price_minor"]
            if type(price) is not int or price < 0:
                raise Refusal(422, "INVALID_PRICE")
            total += price * qty
            items.append(
                dict(menu_item_id=item, quantity=qty, unit_price_minor=price, item_name=m["name"])
            )
        if not 0 < total < 2**63:
            raise Refusal(422, "INVALID_TOTAL")
        return Quote(total, items)


class OrderRules:
    def is_next(self, current: str, target: str) -> bool:
        return {
            "PLACED": "ACCEPTED",
            "ACCEPTED": "READY",
            "READY": "PICKED_UP",
            "PICKED_UP": "DELIVERED",
        }.get(current) == target

    def pending_deadline(self, facts: Row) -> datetime | None:
        if facts["status"] == "PLACED":
            if facts.get("paid_at"):
                return facts["paid_at"] + timedelta(minutes=5)
            return facts["placed_at"] + timedelta(minutes=10)
        return None

    def due_reason(self, facts: Row, now: datetime) -> str | None:
        due = self.pending_deadline(facts)
        if due and now >= due:
            return "RESTAURANT_TIMEOUT" if facts.get("paid_at") else "PAYMENT_TIMEOUT"
        return None

    def transition(
        self, facts: Row, target: str, principal: Principal, reason: str | None
    ) -> str | None:
        current = facts["status"]
        if target == "CANCELLED":
            allowed = {
                "CUSTOMER": {"PLACED"},
                "RESTAURANT": {"PLACED", "ACCEPTED"},
                "ADMIN": {"PLACED", "ACCEPTED", "READY"},
            }
            if current not in allowed.get(principal.role, ()):
                raise Refusal(409, "CANNOT_CANCEL")
            if principal.role == "ADMIN" and not (reason or "").strip():
                raise Refusal(422, "REASON_REQUIRED")
            return reason or principal.role + "_CANCELLED"
        if reason is not None:
            raise Refusal(422, "UNEXPECTED_REASON")
        if not facts.get("paid_at") or not self.is_next(current, target):
            raise Refusal(409, "INVALID_TRANSITION")
        if target in {"PICKED_UP", "DELIVERED"} and facts.get("rider_id") != principal.id:
            raise Refusal(409, "NO_ASSIGNMENT")
        return None
