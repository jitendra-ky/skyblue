from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row


class ActorReader(Protocol):
    async def enabled_actor(self, actor_id: int) -> Row | None: ...


class IdentityRepository(ActorReader, Protocol):
    async def create_profiles(self, request: Row) -> Row: ...


class CreateEvalActorsHandler:
    def __init__(
        self, repository: IdentityRepository, issue: Callable[[int, str], str], enabled: bool
    ) -> None:
        self.repo = repository
        self.issue = issue
        self.enabled = enabled

    async def handle(self, request: Row) -> Row:
        if not self.enabled:
            raise Refusal(404, "NOT_FOUND")
        if (
            any(
                type(request[k]) is not int or not 0 <= request[k] <= 1000
                for k in ("customers", "riders", "restaurants")
            )
            or not 1 <= request["rider_capacity"] <= 1000
        ):
            raise Refusal(422, "INVALID_PROFILES")
        profiles = await self.repo.create_profiles(request)
        return {
            group: [
                {
                    "id": str(p["id"]),
                    "token": self.issue(p["id"], p["role"]),
                    **({"capacity": request["rider_capacity"]} if group == "riders" else {}),
                }
                for p in rows
            ]
            for group, rows in profiles.items()
        }
