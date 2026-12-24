from __future__ import annotations

from tomato.identity.contracts import Principal
from tomato.identity.rules import AccessRules
from tomato.shared.types import Role


def test_scope_and_closed_access() -> None:
    rules = AccessRules()
    assert rules.authorize(Principal(1, Role.CUSTOMER), "read", {"customer_id": 1})
    assert not rules.authorize(Principal(2, Role.CUSTOMER), "read", {"customer_id": 1})
    assert not rules.authorize(Principal(1, Role.RIDER), "read", {"rider_id": None})
    assert not rules.authorize(Principal(1, Role.ADMIN), "READY", {})
    assert not rules.authorize(Principal(1, Role.RESTAURANT), "read", {"restaurant_id": 1})
