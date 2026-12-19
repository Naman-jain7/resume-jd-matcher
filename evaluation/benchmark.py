"""Run with TEST_DATABASE_URL pointing to a disposable database and local Ollama."""
import os
import json
from collections import Counter
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient

from app.main import app
from evaluation.match_quality import JOB, CASES, document
from src.ingestion.loader import DOCX_CONTENT_TYPE


def benchmark(client):
    calls = Counter()
    sync, asynchronous = httpx.Client.send, httpx.AsyncClient.send

    def count(request):
        if request.url.path in ("/api/chat", "/api/embed"):
            calls[request.url.path] += 1

    def send(self, request, **kwargs):
        count(request)
        return sync(self, request, **kwargs)

    async def asend(self, request, **kwargs):
        count(request)
        return await asynchronous(self, request, **kwargs)

    credentials = dict(username="benchmark", password=uuid4().hex)
    client.post("/api/accounts/register", json=credentials).raise_for_status()
    token = client.post("/api/accounts/login", json=credentials).json()["access_token"]
    headers = {"Authorization": "Bearer " + token}
    files = [("files", (f"{i}.docx", document(text), DOCX_CONTENT_TYPE)) for i,(text,_) in enumerate(CASES)]
    path = "/api/batches"
    for phase in ("upload", "rematch"):
        calls.clear()
        with patch.object(httpx.Client, "send", send), patch.object(httpx.AsyncClient, "send", asend):
            start = perf_counter()
            res = client.post(path, headers=headers, data={"job_description": JOB},
                              files=files if phase == "upload" else None)
            elapsed = perf_counter() - start
        res.raise_for_status()
        path = "/api/batches/" + res.json()["id"]
        reports = [row["report"] for row in client.get(path, headers=headers).json()]
        path += "/rematch"
        assert len(reports) == len(CASES) and all(reports), reports
        expected = [{"kubernetes": status, "postgresql": "demonstrated"} for status in ("demonstrated","negated")]
        labels = [{r["term"].lower(): r["status"] for r in report["evidence"]} for report in reports]
        print(json.dumps(dict(phase=phase, seconds=round(elapsed, 3), calls=calls,
            scores=[r["match_score"] for r in reports], expected=[s for _,s in CASES],
            labels=labels, correct=sum(got.get(k)==v for got,want in zip(labels,expected) for k,v in want.items()),
            held=[bool(r["review_reasons"]) for r in reports],
            retrieval=[r["versions"]["retrieval"] for r in reports])), flush=True)


if __name__ == "__main__":
    url = os.environ["TEST_DATABASE_URL"]
    schema = "bench_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            db.execute(sql.SQL("SET search_path TO {},public").format(sql.Identifier(schema)))
            for file in [Path("database/schema.sql"), *sorted(Path("database/migrations").glob("00[2-9]*.sql"))]:
                db.execute(file.read_bytes())
            settings = dict(DB_DSN=make_conninfo(url, options=f"-c search_path={schema},public"),
                            LANGSMITH_TRACING="false")
            with patch.dict(os.environ, settings), TestClient(app) as client:
                benchmark(client)
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
