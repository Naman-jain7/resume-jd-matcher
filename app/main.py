from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from configs.app import AppConfig
from app.api.auth import router as account_router
from app.api.matcher import matcher_router
from src.utils.logger import APP_LOGGER
from src.llm.factory import routes

routes()  # Validate selected models and credentials before accepting uploads.

app_config = AppConfig.model_validate({})
app = FastAPI(title=app_config.APP_NAME, version=app_config.APP_VERSION)
class UploadLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        from fastapi import HTTPException
        from src.ingestion.loader import MAX_BATCH_BYTES

        if scope["type"] != "http" or scope["path"] not in ("/api/batches", "/api/match"):
            return await self.app(scope, receive, send)
        remaining = MAX_BATCH_BYTES + 1024**2  # multipart headers and job

        async def limited_receive():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Upload exceeds the batch limit.")
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(UploadLimit)
app.include_router(account_router)
app.include_router(matcher_router)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    # Validation errors can contain submitted passwords or recovery codes.
    return JSONResponse(status_code=422, content={"detail": "Invalid or missing request fields."})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    reference = uuid4().hex
    APP_LOGGER.error("request_failed id=%s type=%s", reference, type(exc).__name__)
    return JSONResponse(status_code=500, content={"detail": f"Request failed. Reference {reference}"})
