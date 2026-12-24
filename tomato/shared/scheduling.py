from datetime import timedelta


def track_position(work, order_id, offer_id, position):
    work.schedule("RefreshEta", order_id)
    for age in (15, 60):
        work.schedule(
            "CheckFreshness",
            order_id,
            position["usable_at"] + timedelta(seconds=age),
            offer_id=offer_id,
            position_revision=position["revision"],
            age=age,
        )
