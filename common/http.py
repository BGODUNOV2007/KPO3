import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError

MAX_UPLOAD = 10 * 1024 * 1024
log = logging.getLogger("vyshbuild")


class ServiceError(Exception):
    def __init__(self, service: str, message: str, status: int = 503, **context):
        self.status = status
        self.detail = {
            "code": "upstream_timeout" if status == 504 else "upstream_error",
            "service": service,
            "message": message,
            **context,
        }


async def call(client: httpx.AsyncClient, service: str, method: str, url: str, **kwargs) -> httpx.Response:
    try:
        # Общий deadline дополняет HTTPX connect/read/write/pool timeouts.
        async with asyncio.timeout(25):
            response = await client.request(method, url, **kwargs)
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ServiceError(service, "Сервис не ответил вовремя. Повторите запрос позже.", 504) from exc
    except httpx.RequestError as exc:
        raise ServiceError(service, "Сервис недоступен. Повторите запрос позже.") from exc
    if response.is_error:
        status = response.status_code if response.status_code in (404, 409, 413, 415, 422) else 502
        raise ServiceError(service, "Сервис вернул ошибку.", status, upstream_status=response.status_code)
    return response


def json_body(response: httpx.Response, service: str):
    try:
        return response.json()
    except ValueError as exc:
        raise ServiceError(service, "Сервис вернул некорректный JSON.", 502) from exc


def validated_body(response: httpx.Response, service: str, schema):
    try:
        return TypeAdapter(schema).validate_python(json_body(response, service))
    except ValidationError as exc:
        raise ServiceError(service, "Ответ сервиса не соответствует контракту API.", 502) from exc


async def read_upload(file: UploadFile) -> bytes:
    try:
        data = await file.read(MAX_UPLOAD + 1)
    finally:
        await file.close()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Максимальный размер файла — 10 МиБ.")
    return data


class BodyLimit:
    """Ограничивает и chunked multipart до разбора формы Starlette."""

    def __init__(self, app, limit: int = MAX_UPLOAD + 1024 * 1024):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        size = 0

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > self.limit:
                raise HTTPException(413, "Тело запроса слишком большое.")
            return message

        await self.app(scope, limited_receive, send)


def create_app(title: str) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=3), trust_env=False) as client:
            app.state.http = client
            yield

    app = FastAPI(title=title, version="1.0.0", lifespan=lifespan)
    app.add_middleware(BodyLimit)

    @app.exception_handler(ServiceError)
    async def upstream_error(request: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.status, content={"error": exc.detail})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        log.exception("Ошибка обработки %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": {"code": "internal_error", "message": "Внутренняя ошибка сервиса; подробности в журнале."}
            },
        )

    @app.get("/health", tags=["Состояние"])
    def health():
        return {"status": "ok", "service": title}

    return app
