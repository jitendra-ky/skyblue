import jwt
import pytest
from sqlalchemy import text

from tomato.shared.exceptions import Refusal

pytestmark = pytest.mark.anyio


async def test_roles_and_tokens(app, db, profiles, settings):
    for group in ("customers", "restaurants", "riders"):
        person = profiles[group][0]
        principal = await app.call(lambda h, person=person: h.auth.authenticate(person["token"]))
        assert principal.role == group[:-1].upper()
        assert str(principal.id) == person["id"]
    async with db.sessions.begin() as s:
        uid = await s.scalar(text("insert into actors(role) values('ADMIN') returning id"))
        assert await s.scalar(text("select count(*) from menu_items")) == 4

    async def admin(h):
        return h.auth.issue(uid, "ADMIN")

    token = await app.call(admin)
    assert (await app.call(lambda h: h.auth.authenticate(token))).role == "ADMIN"
    claims = jwt.decode(token, options={"verify_signature": False})
    for update in (
        {"exp": 1},
        {"iss": "evil"},
        {"aud": "evil"},
        {"role": "RIDER"},
        {"env": "prod"},
    ):
        forged = jwt.encode(
            claims | update, settings.jwt_secret.get_secret_value(), algorithm="HS256"
        )
        with pytest.raises(Refusal, match="INVALID_TOKEN"):
            await app.call(lambda h, t=forged: h.auth.authenticate(t))
    async with db.sessions.begin() as s:
        await s.execute(text("update actors set enabled=false"))
    for bad in (token, "bad.token", jwt.encode(claims, "x" * 40)):
        with pytest.raises(Refusal, match="INVALID_TOKEN"):
            await app.call(lambda h, t=bad: h.auth.authenticate(t))
