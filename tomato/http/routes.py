import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import PaymentOutcome, Row
from tomato.tracking.handlers import cursor

from .schemas import (
    Basket,
    Change,
    ErrorResponse,
    Evaluation,
    Location,
    OrderReceipt,
    PublicId,
    Question,
)
from .webhook import WebhookVerifier


async def frames(stream: AsyncGenerator[Row | None, None]) -> AsyncGenerator[str, None]:
    try:
        async for view in stream:
            if view is None:
                yield ": heartbeat\n\n"
                continue
            revision, phase = cursor(view)
            data = json.dumps(jsonable_encoder(view), separators=(",", ":"))
            yield f"id: {view['id']}:{revision}:{phase}\nevent: order\ndata: {data}\n\n"
    finally:
        await stream.aclose()


class HttpRoutes:
    def __init__(self, app: Application) -> None:
        self.app = app
        secret = app.settings.webhook_secret
        self.verifier = WebhookVerifier(secret.get_secret_value() if secret else None)

    async def authenticate(
        self,
        request: Request,
        token: Annotated[
            HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
        ],
    ) -> Principal:
        if not token or len(request.headers.getlist("authorization")) != 1:
            raise Refusal(401, "INVALID_TOKEN")
        return await self.app.call(lambda h: h.auth.authenticate(token.credentials))

    def register(self, api: FastAPI) -> None:
        app = self.app
        Actor = Annotated[Principal, Depends(self.authenticate)]
        routes = APIRouter(
            prefix="/api",
            responses={
                code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 503)
            },
        )

        @routes.post(
            "/orders",
            response_model=OrderReceipt,
            status_code=201,
            responses={200: {"model": OrderReceipt}},
        )
        async def checkout(
            actor: Actor,
            body: Basket,
            response: Response,
            request: Request,
            key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
        ) -> Row:
            if not key or len(request.headers.getlist("idempotency-key")) != 1:
                raise Refusal(400, "INVALID_KEY")
            code, result = await app.call(
                lambda h: h.place.handle(actor, body.model_dump() | {"key": key})
            )
            response.status_code = code
            return result

        @routes.post("/orders/{id}/status", response_model=OrderReceipt)
        async def change_status(actor: Actor, id: PublicId, body: Change) -> Row:
            result = await app.call(lambda h: h.status.handle(actor, id, body.status, body.reason))
            if isinstance(result, Refusal):
                raise result
            return result

        @routes.get("/orders/{id}")
        async def read_order(actor: Actor, id: PublicId) -> Row:
            return await app.get.handle(actor, id)

        @routes.post("/riders/{id}/location")
        async def location(actor: Actor, id: PublicId, body: Location) -> Row:
            return await app.call(lambda h: h.report.handle(actor, id, body.model_dump()))

        @routes.get("/riders/{id}/offers")
        async def inbox(actor: Actor, id: PublicId) -> Row:
            return await app.call(lambda h: h.offers.handle(actor, id))

        @routes.post("/riders/{id}/offers/{offerId}/accept")
        async def accept(actor: Actor, id: PublicId, offerId: PublicId, request: Request) -> Row:
            if await request.body() not in (b"", b"{}"):
                raise Refusal(422, "UNEXPECTED_BODY")
            result = await app.call(lambda h: h.accept.handle(actor, id, offerId))
            if isinstance(result, Refusal):
                raise result
            return result

        @routes.get(
            "/orders/{id}/track",
            response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}}},
        )
        async def track(actor: Actor, id: PublicId) -> StreamingResponse:
            stream = await app.track.handle(actor, id)
            return StreamingResponse(
                frames(stream),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
            )

        @routes.post(
            "/payments/webhook",
            responses={202: {"description": "Review opened"}},
            openapi_extra={
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "example": {
                                "id": "evt_101",
                                "type": "payment.succeeded",
                                "data": {"order_id": "101", "amount": 1250},
                            }
                        }
                    },
                }
            },
        )
        async def webhook(
            request: Request,
            response: Response,
            signature: Annotated[list[str] | None, Header(alias="X-Signature")] = None,
        ) -> Row:
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 65536:
                    raise Refusal(400, "PAYLOAD_TOO_LARGE")
                raw.extend(chunk)
            event = self.verifier.verify_delivery(bytes(raw), signature or [], datetime.now(UTC))
            result = await app.call(lambda h: h.pay.handle(event))
            if isinstance(result, Refusal):
                raise result
            if result == PaymentOutcome.UNKNOWN_ORDER:
                raise Refusal(404, result)
            if result == PaymentOutcome.AMOUNT_MISMATCH:
                raise Refusal(422, result)
            response.status_code = 200 if result == PaymentOutcome.APPLIED else 202
            return {"outcome": result}

        @routes.post("/support/ask")
        async def support(actor: Actor, body: Question) -> Row:
            return await app.ask.handle(actor, body.order_id, body.question)

        if app.settings.eval_enabled:

            @routes.post("/eval/actors")
            async def provision(body: Evaluation) -> Row:
                return await app.call(lambda h: h.eval.handle(body.model_dump()))

        api.include_router(routes)
