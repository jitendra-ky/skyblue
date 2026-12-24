from datetime import datetime
from typing import Protocol


class UnitOfWork(Protocol):
    async def now(self) -> datetime: ...
    def schedule(
        self, kind: str, target: int, due: datetime | None = None, **inputs: int
    ) -> None: ...
