from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from tomato.shared.types import Role, Row


@dataclass(frozen=True)
class Principal:
    id: int
    role: Role
    expires: int | None = None


class Authorizer(Protocol):
    def authorize(self, principal: Principal, action: str, relation: Row) -> bool: ...
    def require(self, principal: Principal, action: str, relation: Row) -> None: ...
