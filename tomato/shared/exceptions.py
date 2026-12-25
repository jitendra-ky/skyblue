from __future__ import annotations


class Refusal(Exception):
    def __init__(
        self, status: int, code: str, message: str | None = None, *, retry_after: int | None = None
    ) -> None:
        self.status = status
        self.code = code
        self.message = message or code.replace("_", " ").capitalize() + "."
        self.retry_after = retry_after
        super().__init__(code)


class RetryTransaction(Exception):
    """Release all locks and rediscover the write set."""


class LostClaim(Exception):
    """A worker no longer owns this attempt."""
