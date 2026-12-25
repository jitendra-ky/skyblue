import asyncio
import re
from datetime import UTC, datetime
from uuid import uuid4

from tomato.identity.contracts import Authorizer, Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row
from tomato.tracking.contracts import OrderSnapshotReader

from .ports import DelayAssessmentUnitOfWork, DelayEvidenceReader, SupportModel, ToolAuditWriter
from .rules import DelayRules, wording


def safe_snapshot(view: Row) -> Row:
    # Never pass arbitrary fields from a read model to a model provider.
    return {
        k: view["relation"].get(k)
        for k in (
            "id",
            "paid_at",
            "placed_at",
            "accepted_at",
            "ready_at",
            "picked_up_at",
            "delivered_at",
            "cancelled_at",
            "assigned_at",
            "received_at",
            "first_eta",
            "expected_pickup_at",
            "under_review",
        )
    } | {
        k: view["public"][k]
        for k in ("progress", "status", "revision", "as_of", "freshness", "eta")
    }


class SupportTools:
    def __init__(
        self,
        reader: OrderSnapshotReader,
        evidence: DelayEvidenceReader,
        rules: DelayRules,
        access: Authorizer,
    ) -> None:
        self.reader = reader
        self.evidence = evidence
        self.rules = rules
        self.access = access

    async def get_order_snapshot(self, actor: Principal, oid: int) -> Row:
        view = await self.reader.read_snapshot(actor, oid)
        self.access.require(actor, "ask", view["relation"])
        return safe_snapshot(view)

    async def get_delay_assessment(self, f: Row) -> Row | None:
        evidence = await self.evidence.read_at(f["id"], f["revision"], f["as_of"])
        if evidence is None:
            return None
        return self.rules.assess_delay(f, evidence)


class AskSupportHandler:
    def __init__(
        self, tools: SupportTools, audit: ToolAuditWriter, model: SupportModel | None
    ) -> None:
        self.tools = tools
        self.audit = audit
        self.model = model

    async def handle(self, actor: Principal, oid: int, question: str) -> Row:
        if actor.role != "CUSTOMER":
            raise Refusal(403, "FORBIDDEN")
        if not oid or not question.strip():
            raise Refusal(422, "ORDER_AND_QUESTION_REQUIRED")
        try:
            async with asyncio.timeout(7.8):
                return await self.answer(actor, oid, question)
        except Refusal:
            raise
        except Exception:
            raise Refusal(503, "SUPPORT_UNAVAILABLE") from None

    async def answer(self, actor: Principal, oid: int, question: str) -> Row:
        scope = await self.tools.reader.read_snapshot(actor, oid)
        self.tools.access.require(actor, "ask", scope["relation"])
        request = uuid4()
        call_no = 0

        async def audit(name: str, facts: Row | None, outcome: str) -> None:
            nonlocal call_no
            call_no += 1
            await self.audit.record_call(
                request,
                call_no,
                actor.id,
                oid,
                facts["revision"] if facts else None,
                name,
                outcome,
                facts["as_of"] if facts else datetime.now(UTC),
            )

        async def snapshot() -> Row:
            try:
                f = await self.tools.get_order_snapshot(actor, oid)
            except Exception:
                await audit("get_order_snapshot", None, "UNAVAILABLE")
                raise
            await audit("get_order_snapshot", f, "OK")
            return f

        delay = bool(
            re.search(r"why|late|delay|wait|changed?|long|slower|overdue|behind", question, re.I)
        )
        model = self.model
        if model:
            try:
                async with asyncio.timeout(2.5):
                    calls = await model.request_tools(
                        "Why is my order late?" if delay else "Where is my order?"
                    )
                delay = delay or "get_delay_assessment" in calls
            except Exception:
                model = None
        for attempt in range(2):
            f = await snapshot()
            assessment = None
            if delay:
                try:
                    async with asyncio.timeout(1):
                        assessment = await self.tools.get_delay_assessment(f)
                except Exception:
                    assessment = None
                await audit("get_delay_assessment", f, "OK" if assessment else "UNAVAILABLE")
            options = wording(f, assessment)
            answer = options[0]
            if model and attempt == 0:
                try:
                    async with asyncio.timeout(2.5):
                        proposal = await model.explain(options)
                    if proposal in options:
                        answer = proposal
                except Exception:
                    pass
            latest = await snapshot()
            if all(
                f[k] == latest[k]
                for k in ("revision", "status", "progress", "eta", "freshness", "under_review")
            ):
                break
        else:
            f = latest
            answer = wording(f, None)[0]
        return dict(
            order_id=str(oid), status=f["status"], as_of=f["as_of"], eta=f["eta"], answer=answer
        )


class AssessDelayJobHandler:
    def __init__(self, work: DelayAssessmentUnitOfWork, rules: DelayRules) -> None:
        self.work = work
        self.rules = rules

    async def run(self, claim: Row) -> None:
        f = await self.work.snapshot(claim["order_id"])
        if not f:
            return
        evidence = await self.work.read_at(f["id"], f["revision"], f["as_of"])
        if evidence is not None:
            await self.work.save_assessment_if_current(f, self.rules.assess_delay(f, evidence))
