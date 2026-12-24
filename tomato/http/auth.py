from __future__ import annotations

import time

import jwt

from tomato.config import Settings
from tomato.identity.contracts import Principal
from tomato.identity.handlers import IdentityRepository
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Role


class JwtAuth:
    def __init__(self, settings: Settings, repository: IdentityRepository) -> None:
        self.settings = settings
        self.repo = repository

    def secret(self) -> str:
        key = self.settings.jwt_secret
        if not key or len(key.get_secret_value().encode()) < 32:
            raise Refusal(503, "AUTH_UNAVAILABLE")
        return key.get_secret_value()

    def issue(self, actor_id: int, role: str) -> str:
        now = int(time.time())
        return jwt.encode(
            {
                "sub": str(actor_id),
                "role": role,
                "iat": now,
                "exp": now + 60 * self.settings.token_minutes,
                "iss": self.settings.jwt_issuer,
                "aud": self.settings.jwt_audience,
                "env": self.settings.environment,
            },
            self.secret(),
            algorithm="HS256",
        )

    async def authenticate(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self.secret(),
                algorithms=["HS256"],
                issuer=self.settings.jwt_issuer,
                audience=self.settings.jwt_audience,
                options={"require": ["sub", "exp", "iat", "role", "env"]},
            )
            uid = int(claims["sub"])
            if (
                not 0 < uid < 2**63
                or claims["env"] != self.settings.environment
                or type(claims["exp"]) is not int
            ):
                raise ValueError()
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
            raise Refusal(401, "INVALID_TOKEN") from None
        actor = await self.repo.enabled_actor(uid)
        if not actor or actor["role"] != claims["role"]:
            raise Refusal(401, "INVALID_TOKEN")
        return Principal(uid, Role(actor["role"]), claims["exp"])
