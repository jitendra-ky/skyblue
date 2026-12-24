from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Principal:
    id: int
    role: str
    expires: int | None = None


class Authorizer(Protocol):
    def authorize(self, principal: Principal, action: str, relation: dict) -> bool: ...
    def require(self, principal: Principal, action: str, relation: dict) -> None: ...
