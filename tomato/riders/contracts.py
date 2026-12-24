from __future__ import annotations

from datetime import datetime
from typing import Protocol

from tomato.shared.types import Row


class RiderAvailability(Protocol):
    def is_online(self, position: Row | None, now: datetime) -> bool: ...
    def has_slot(self, rider: Row) -> bool: ...
