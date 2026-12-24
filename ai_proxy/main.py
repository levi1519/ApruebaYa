import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import providers
import pubsub

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SHARED_SECRET_HEADER = "X-Internal-Secret"


class GenerateRequest(BaseModel):
    job_id: str
    provider: str
    system_prompt: str
    user_prompt: str
    model: str | None = None
    max_tokens: int | None = None
    callback_url: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("ai_proxy starting — single-instance pub/sub active")
    if not os.getenv("INTERNAL_API_SECRET", ""):
        logger.error("INTERNAL_API_SECRET is NOT SET — all /generate requests will fail with 500")
    yield
    logger.info("ai_proxy shutting down")


app = FastAPI(lifespan=lifespan)

allowed_origin = os.getenv("ALLOWED_ORIGIN", "https://subjectsupport-latammvp-production.up.railway.app")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[allowed_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _verify_secret(request: Request) -> None:
    secret = os.getenv("INTERNAL_API_SECRET", "")
    if not secret:
        raise HTTPException(status_code=500, detail="INTERNAL_API_SECRET not configured")
    header_val = request.headers.get(SHARED_SECRET_HEADER, "")
    if header_val != secret:
        raise HTTPException(status_code=401, detail="Unauthorized")


async def _run_generation(job_id: str, provider: str, system_prompt: str, user_prompt: str, model: str | None, max_tokens: int | None, callback_url: str) -> None:
    result: dict[str, Any] | None = None
    error: str | None = None

    try:
        if provider == "deepseek":
            result = await providers.call_deepseek_async(system_prompt, user_prompt, model, max_tokens)
        elif provider == "grok":
            result = await providers.call_grok_async(system_prompt, user_prompt, model, max_tokens)
        else:
            error = f"Unknown provider: {provider}"

        if result is None and error is None:
            error = "Provider returned no result"
    except Exception as e:
        error = str(e)
        logger.error("_run_generation: exception for job %s — %s", job_id, str(e), exc_info=True)

    callback_payload: dict[str, Any]
    if error:
        callback_payload = {"job_id": job_id, "status": "failed", "error": error}
    else:
        callback_payload = {"job_id": job_id, "status": "done", "result": result}

    secret = os.getenv("INTERNAL_API_SECRET", "")
    callback_headers = {}
    if secret:
        callback_headers[SHARED_SECRET_HEADER] = secret

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.post(callback_url, json=callback_payload, headers=callback_headers)
    except Exception as e:
        logger.warning("_run_generation: callback to %s failed for job %s — %s", callback_url, job_id, str(e))

    pubsub.publish(job_id, callback_payload)


@app.post("/generate")
async def generate(body: GenerateRequest, background_tasks: BackgroundTasks, request: Request):
    _verify_secret(request)

    background_tasks.add_task(
        _run_generation,
        body.job_id,
        body.provider,
        body.system_prompt,
        body.user_prompt,
        body.model,
        body.max_tokens,
        body.callback_url,
    )

    return {"job_id": body.job_id, "status": "accepted"}


async def _event_stream(job_id: str) -> AsyncGenerator[str, None]:
    queue = pubsub.subscribe(job_id)
    try:
        # Replay for late subscribers: if the job already finished, emit its
        # stored terminal event immediately instead of waiting forever.
        stored = pubsub.get_terminal_event(job_id)
        if stored is not None:
            yield f"data: {json.dumps(stored, ensure_ascii=False)}\n\n"
            return
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15.0)
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                if event.get("status") in ("done", "failed"):
                    return
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
    finally:
        pubsub.unsubscribe(job_id, queue)


@app.get("/events/{job_id}")
async def events(job_id: str):
    return StreamingResponse(
        _event_stream(job_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/health")
async def health():
    return {"status": "ok"}
