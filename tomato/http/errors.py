import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from tomato.shared.exceptions import Refusal


def install_errors(app: FastAPI) -> None:
    @app.exception_handler(Refusal)
    async def refusal(request: Request, exc: Refusal) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": exc.code, "message": exc.message, "request_id": uuid4().hex}},
            status_code=exc.status,
            headers={"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None,
        )

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        malformed = any(e["type"] == "json_invalid" for e in exc.errors())
        return await refusal(request, Refusal(400 if malformed else 422, "INVALID_INPUT"))

    @app.exception_handler(HTTPException)
    async def http(request: Request, exc: HTTPException) -> JSONResponse:
        return await refusal(
            request,
            Refusal(exc.status_code, "NOT_FOUND" if exc.status_code == 404 else "REQUEST_ERROR"),
        )

    @app.exception_handler(SQLAlchemyError)
    async def database(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logging.getLogger(__name__).error("storage unavailable type=%s", type(exc).__name__)
        return await refusal(request, Refusal(503, "STORAGE_UNAVAILABLE"))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        return await refusal(request, Refusal(500, "INTERNAL_ERROR"))
