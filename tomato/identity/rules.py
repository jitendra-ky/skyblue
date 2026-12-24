from __future__ import annotations

from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row

ACTIONS = {
    "CUSTOMER": {"place", "read", "track", "ask", "CANCELLED"},
    "RESTAURANT": {"read", "ACCEPTED", "READY", "CANCELLED"},
    "RIDER": {"read", "list", "report", "accept", "PICKED_UP", "DELIVERED"},
    "ADMIN": {"read", "CANCELLED"},
}


class AccessRules:
    def authorize(self, principal: Principal, action: str, relation: Row) -> bool:
        if action not in ACTIONS.get(principal.role, ()):
            return False
        match principal.role:
            case "CUSTOMER":
                return principal.id == relation.get("customer_id")
            case "RESTAURANT":
                return principal.id == relation.get("restaurant_id") and bool(
                    relation.get("paid_at")
                )
            case "RIDER":
                return principal.id == relation.get("rider_id")
            case "ADMIN":
                return True
        return False

    def require(self, principal: Principal, action: str, relation: Row) -> None:
        if action not in ACTIONS.get(principal.role, ()):
            raise Refusal(403, "FORBIDDEN")
        if not self.authorize(principal, action, relation):
            raise Refusal(404, "NOT_FOUND")
