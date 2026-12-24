from __future__ import annotations

import math
from datetime import datetime, timedelta

from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row


class RiderRules:
    def is_online(self, position: Row | None, now: datetime) -> bool:
        return bool(
            position
            and position.get("received_at")
            and now - position["received_at"] < timedelta(seconds=60)
        )

    def has_slot(self, rider: Row) -> bool:
        return rider["active_load"] < rider["capacity"]

    def accept_sample(self, old: Row | None, ping: Row, now: datetime) -> Row | None:
        for k, bound in (("lat", 90), ("lng", 180)):
            if (
                type(ping[k]) not in (float, int)
                or not math.isfinite(ping[k])
                or abs(ping[k]) > bound
            ):
                raise Refusal(422, "INVALID_COORDINATES")
        session, seq = ping.get("source_session"), ping.get("source_sequence")
        if seq is not None and (type(seq) is not int or not 0 <= seq < 2**63):
            raise Refusal(422, "INVALID_SEQUENCE")
        captured = ping.get("captured_at")
        if captured:
            if captured.tzinfo is None or captured > now + timedelta(seconds=5):
                raise Refusal(422, "INVALID_OBSERVATION")
            if now - captured >= timedelta(seconds=60) or (old and captured <= old["usable_at"]):
                return None
        if (
            old
            and seq is not None
            and old["source_session"] == session
            and old["source_sequence"] is not None
            and seq <= old["source_sequence"]
        ):
            return None
        if old and seq is None and session in (None, old["source_session"]):
            session, seq = old["source_session"], old["source_sequence"]
        return dict(
            lat=ping["lat"],
            lng=ping["lng"],
            received_at=now,
            usable_at=min(captured or now, now),
            source_session=session,
            source_sequence=seq,
            online_epoch=(old["online_epoch"] if old else 0) + int(not self.is_online(old, now)),
            revision=old["revision"] + 1 if old else 1,
        )
