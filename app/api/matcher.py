import asyncio
import os
from fastapi.concurrency import contextmanager_in_threadpool
from src.pipeline.state import BatchRequirements, JOB_LIMIT
from src.ingestion.loader import MAX_FILE_BYTES, MAX_BATCH_BYTES

import time
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from src.pipeline.tracing import workflow, stage
from dotenv import load_dotenv
from app.db import history
from app.api.security import analysis_slot, session
from schemas.responses import MatchResponse
from src.ingestion.loader import ResumeInputError, SUPPORTED_FILE_TYPES
from src.utils.logger import APP_LOGGER

load_dotenv()

BATCH_SECONDS = 1500
CANDIDATE_SECONDS = 300

matcher_router = APIRouter(prefix="/api", tags=["matcher"])


async def analyze(upload, job, position=0):
    if not isinstance(upload, dict) and upload.content_type not in SUPPORTED_FILE_TYPES:
        raise HTTPException(400, "Upload a PDF or DOCX resume.")
    reference = uuid4().hex
    started = time.monotonic()
    try:
        with stage("Candidate", saved=isinstance(upload, dict)):
            from src.pipeline.workflow import run_matcher_graph
            if isinstance(upload, dict):
                return await run_matcher_graph(None, job, position=position, saved=MatchResponse.model_validate(upload["report"]))
            return await run_matcher_graph(upload.file, job, upload.content_type, position=position)
    except ResumeInputError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        APP_LOGGER.error("analysis_failed id=%s type=%s", reference, type(exc).__name__)
        raise HTTPException(500, f"Analysis failed. Reference {reference}") from None
    finally:
        APP_LOGGER.info("analysis_complete id=%s duration_ms=%d", reference, (time.monotonic()-started)*1000)


@workflow("Resume matching batch")
async def run_batch(files, job, owner, *, single=False):
    if not job.strip() or len(job) > JOB_LIMIT or not 1 <= len(files) <= 25:
        raise HTTPException(400, f"Provide up to {JOB_LIMIT} job characters and 1–25 resumes.")
    sizes = [0 if isinstance(upload, dict) else upload.size for upload in files]
    if any(size is None or size > MAX_FILE_BYTES for size in sizes) or sum(sizes) > MAX_BATCH_BYTES:
        raise HTTPException(413, f"Limit {MAX_FILE_BYTES} bytes per file and {MAX_BATCH_BYTES} per batch.")
    async with contextmanager_in_threadpool(analysis_slot(owner)):
        with stage("Create batch", candidates=len(files)):
            batch = await asyncio.to_thread(history.start_batch, owner, job, [f["filename"] if isinstance(f, dict) else f.filename or "resume" for f in files])
        requirements = BatchRequirements(job, owner=owner, batch_id=batch)
        deadline = time.monotonic() + BATCH_SECONDS

        async def process(index, upload):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if single:
                    raise HTTPException(504, "Batch timed out.")
                return
            try:
                async with asyncio.timeout(min(remaining, CANDIDATE_SECONDS)):
                    result = await analyze(upload, requirements, index)
            except (TimeoutError, HTTPException) as exc:
                failure = exc if isinstance(exc, HTTPException) else HTTPException(504, "Analysis timed out. Re-upload to retry.")
                with stage("Save candidate", failed=True):
                    await asyncio.to_thread(history.save_candidate, owner, batch, index, None, failure.detail)
                if single:
                    raise failure
            else:
                with stage("Save candidate", failed=False):
                    await asyncio.to_thread(history.save_candidate, owner, batch, index, result.model_dump(), None)
                if single:
                    return result
        if single:
            return await process(0, files[0])

        # One iterator per request, consumed on the event loop. Never share a
        # mutable candidate index between concurrent workers.
        pending = enumerate(files)

        async def worker():
            for index, upload in pending:
                if time.monotonic() >= deadline:
                    return
                await process(index, upload)

        try:
            limit = int(os.getenv("MATCHER_WORKERS", "2"))
        except ValueError:
            limit = 2
        concurrency = max(1, min(4, len(files), limit))
        async with asyncio.TaskGroup() as group:
            for _ in range(concurrency):
                group.create_task(worker())
        if time.monotonic() >= deadline:
            await asyncio.to_thread(history.interrupt_pending, owner, batch, "Batch timed out. Re-upload to retry.")
        return {"id": batch}


@matcher_router.post("/match", response_model=MatchResponse)
async def match_resume(resume_file: UploadFile = File(...), job_description: str = Form(...), user=Depends(session)):
    return await run_batch([resume_file], job_description, user["id"], single=True)


@matcher_router.post("/batches")
async def batch(files: list[UploadFile] = File(...), job_description: str = Form(...), user=Depends(session)):
    return await run_batch(files, job_description, user["id"])


@matcher_router.post("/batches/{batch_id}/rematch")
async def rematch(batch_id: str, job_description: str = Form(...), user=Depends(session)):
    rows = await asyncio.to_thread(history.candidates, user["id"], batch_id)
    saved = [row for row in rows if row["report"] and row["report"].get("extracted_text")]
    if not saved:
        raise HTTPException(404, "No saved resume text available.")
    return await run_batch(saved, job_description, user["id"])


@matcher_router.get("/batches")
def batches(user=Depends(session)):
    return history.history(user["id"])


@matcher_router.get("/batches/{batch_id}")
def details(batch_id: str, user=Depends(session)):
    rows = history.candidates(user["id"], batch_id)
    if not rows:
        raise HTTPException(404, "Batch unavailable.")
    return rows


@matcher_router.delete("/batches/{batch_id}", status_code=204)
def delete_batch(batch_id: str, user=Depends(session)):
    deleted = history.delete_batch(user["id"], batch_id)
    if deleted is None:
        raise HTTPException(409, "Wait for your active analysis to finish before deleting history.")
    if not deleted:
        raise HTTPException(404, "Batch unavailable.")


@matcher_router.post("/batches/{batch_id}/candidates/{position}/rewrites")
@workflow("Candidate rewrites")
async def request_rewrites(batch_id: str, position: int, user=Depends(session)):
    owner = user["id"]
    async with contextmanager_in_threadpool(analysis_slot(owner)):
        report = await asyncio.to_thread(history.candidate_report, owner, batch_id, position)
        if not report:
            raise HTTPException(404, "Report unavailable.")
        if report.get("rewrites_pending"):
            from src.pipeline.workflow import generate_rewrites
            try:
                changes = await generate_rewrites(report["extracted_text"])
            except Exception as exc:
                APP_LOGGER.warning("rewrite_failed type=%s", type(exc).__name__)
                raise HTTPException(503, "Suggestions unavailable. Retry later.") from None
            report.setdefault("versions", {})["rewrite"] = changes.pop("rewrite_model", "unknown")
            report.update(changes)
            await asyncio.to_thread(history.save_candidate, owner, batch_id, position, report, None)
        return {key: report.get(key) for key in ("rewrite_suggestions", "rejected_rewrites")}
