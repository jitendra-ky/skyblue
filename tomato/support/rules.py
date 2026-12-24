from __future__ import annotations

from datetime import timedelta

from tomato.shared.types import Row

STAGES = {
    "AWAITING_PAYMENT": "Payment confirmation is pending.",
    "WAITING_FOR_RESTAURANT": "Payment is confirmed. The restaurant has yet to accept your order.",
    "PREPARING": "The restaurant is preparing your order.",
    "FINDING_RIDER": "Your food is ready and we are looking for a rider.",
    "ASSIGNED": "A rider has been assigned and pickup is pending.",
    "PICKED_UP": "Your rider has collected the order and is on the way.",
    "DELIVERED": "Your order was delivered.",
    "CANCELLED": "Your order was cancelled.",
}

REASONS = {
    "RESTAURANT_TIMEOUT": "The restaurant did not accept in time.",
    "PREPARATION_OVERRUN": "Preparation ran past the kitchen’s estimated ready time.",
    "NO_ELIGIBLE_RIDER": "A recent search found no available rider nearby.",
    "OFFER_EXPIRED": "A rider offer expired before it was accepted.",
    "PICKUP_WAIT": "Pickup took longer than estimated.",
    "TRAVEL_ESTIMATE_INCREASED": "The estimated travel time increased.",
    "TRACKING_STALE": "The rider’s last location is out of date.",
    "RIDER_OFFLINE": "The rider has stopped sending location updates.",
    "UNKNOWN": "There is no verified explanation for the delay yet.",
}


class DelayRules:
    def __init__(self, kitchen_minutes: int | None = None) -> None:
        self.kitchen_minutes = kitchen_minutes

    def assess_delay(self, f: Row, evidence: Row) -> Row:
        at = f["delivered_at"] or f["cancelled_at"] or f["as_of"]
        stage = f["progress"]
        reasons: list[Row] = []
        first = f["first_eta"]
        current = f["delivered_at"] or f["eta"]
        shift = round((current - first).total_seconds()) if first and current else None
        past = max(0, int((at - first).total_seconds())) if first else None
        remaining = max(0, int((current - at).total_seconds())) if current else None
        start = (
            f["picked_up_at"]
            or f["assigned_at"]
            or f["ready_at"]
            or f["accepted_at"]
            or f["paid_at"]
            or f["placed_at"]
        )
        wait = max(0, int((at - start).total_seconds()))
        if stage == "AWAITING_PAYMENT" and at < f["placed_at"] + timedelta(minutes=10):
            reasons.append(dict(code="PAYMENT_PENDING", seconds=wait))
        if stage == "WAITING_FOR_RESTAURANT" and at < f["paid_at"] + timedelta(minutes=5):
            reasons.append(dict(code="RESTAURANT_PENDING", seconds=wait))
        if evidence.get("restaurant_timeout"):
            reasons.append(dict(code="RESTAURANT_TIMEOUT"))
        if self.kitchen_minutes and f["accepted_at"]:
            seconds = (
                int(((f["ready_at"] or at) - f["accepted_at"]).total_seconds())
                - self.kitchen_minutes * 60
            )
            if seconds > 0:
                reasons.append(dict(code="PREPARATION_OVERRUN", seconds=seconds))
        for key in ("NO_ELIGIBLE_RIDER", "OFFER_EXPIRED"):
            if evidence.get(key):
                reasons.append(dict(code=key, event_id=evidence[key]))
        expected = f["expected_pickup_at"]
        pickup_lag = 0
        if expected and (f["picked_up_at"] or at) > expected:
            pickup_lag = round(((f["picked_up_at"] or at) - expected).total_seconds())
            reasons.append(dict(code="PICKUP_WAIT", seconds=pickup_lag))
        travel = evidence.get("travel_shift")
        if travel and travel > 0:
            reasons.append(dict(code="TRAVEL_ESTIMATE_INCREASED", seconds=travel))
        if (past or (shift and shift > 0)) and not any(
            r["code"] in {"PICKUP_WAIT", "TRAVEL_ESTIMATE_INCREASED"} for r in reasons
        ):
            reasons.append(dict(code="UNKNOWN"))
        if f.get("received_at") and f["as_of"] - f["received_at"] >= timedelta(seconds=60):
            reasons.append(dict(code="RIDER_OFFLINE", quality=True))
        elif f["freshness"] in {"LAST_KNOWN", "UNAVAILABLE"}:
            reasons.append(dict(code="TRACKING_STALE", quality=True))
        return dict(
            stage=stage,
            eta_shift_seconds=shift,
            past=past,
            remaining=remaining,
            wait=wait,
            contributors=reasons,
        )


def duration(seconds: int) -> str:
    m, s = divmod(abs(seconds), 60)
    return f"{m} min {s} sec" if s else f"{m} min"


def wording(f: Row, assessment: Row | None) -> list[str]:
    sentences = [STAGES[f["progress"]]]
    if f["eta"]:
        sentences.append(f"Estimated arrival is {f['eta']:%H:%M UTC}.")
    elif f["progress"] in {"PICKED_UP", "ASSIGNED"}:
        sentences.append("A current arrival estimate is unavailable.")
    if assessment:
        shift = assessment["eta_shift_seconds"]
        if shift is not None:
            label = "Delivery was" if f["delivered_at"] else "The current estimate is"
            change = (
                duration(shift) + (" later than" if shift > 0 else " earlier than")
                if shift
                else "the same as"
            )
            sentences.append(f"{label} {change} the first estimate.")
        if not f["first_eta"] and f["progress"] not in {"DELIVERED", "CANCELLED"}:
            sentences.append(f"This stage has lasted {duration(assessment['wait'])}.")
        if assessment["past"] and not f["delivered_at"] and not f["cancelled_at"]:
            sentences.append(f"The first estimate passed {duration(assessment['past'])} ago.")
        if f["eta"] and assessment["remaining"] is not None:
            sentences.append(f"Estimated time left is {duration(assessment['remaining'])}.")
        for evidence in assessment["contributors"]:
            code = evidence["code"]
            if code in REASONS:
                if (
                    code in {"OFFER_EXPIRED", "NO_ELIGIBLE_RIDER"}
                    and f["progress"] != "FINDING_RIDER"
                ):
                    continue
                sentences.append(REASONS[code])
    return [" ".join(sentences), " ".join(["Here is the latest update.", *sentences])]
