from datetime import datetime
from typing import Protocol
from uuid import UUID

from tomato.shared.types import Row


class SupportModel(Protocol):
    async def request_tools(self, intent: str) -> list[str]: ...
    async def explain(self, options: list[str]) -> str: ...


class DelayEvidenceReader(Protocol):
    async def read_at(self, order_id: int, revision: int, at: datetime) -> Row | None: ...


class ToolAuditWriter(Protocol):
    async def record_call(
        self,
        request: UUID,
        number: int,
        actor: int,
        oid: int,
        revision: int | None,
        tool: str,
        outcome: str,
        at: datetime,
    ) -> None: ...


class DelayAssessmentUnitOfWork(DelayEvidenceReader, Protocol):
    async def snapshot(self, order_id: int) -> Row | None: ...
    async def save_assessment_if_current(self, facts: Row, result: Row) -> None: ...
