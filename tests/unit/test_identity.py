from tomato.identity.contracts import Principal
from tomato.identity.rules import AccessRules


def test_scope_and_closed_access():
    rules = AccessRules()
    assert rules.authorize(Principal(1, "CUSTOMER"), "read", {"customer_id": 1})
    assert not rules.authorize(Principal(2, "CUSTOMER"), "read", {"customer_id": 1})
    assert not rules.authorize(Principal(1, "RIDER"), "read", {"rider_id": None})
    assert not rules.authorize(Principal(1, "ADMIN"), "READY", {})
    assert not rules.authorize(Principal(1, "RESTAURANT"), "read", {"restaurant_id": 1})
