"""Account-owned JD computation cache. Never cache candidate assessments."""
import hashlib
import json
import math

from psycopg.types.json import Jsonb
from app.db.connection import connect
from schemas.evidence import RequirementPlan
from src.utils.logger import APP_LOGGER


def cache_key(batch):
    payload = ["plan-v1", batch.lines, batch.model_digest, batch.embedding_version]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def load(batch):
    if not batch.owner or batch.model_digest in ("", "unknown"):
        return None, []
    try:
        with connect() as db:
            row = db.execute("""SELECT plan, query_vectors FROM job_cache c
                JOIN analysis_batches b ON c.batch=b.id
                WHERE b.owner=%s AND c.cache_key=%s
                ORDER BY b.created DESC LIMIT 1""", (batch.owner, cache_key(batch))).fetchone()
        if row:
            plan = RequirementPlan.model_validate(row["plan"])
            values = row["query_vectors"]
            if len(values) != len(plan.requirements) or any(
                    not v or not math.isfinite(math.hypot(*v)) or not math.hypot(*v) for v in values):
                values = []
            return plan, values
    except Exception as exc:
        APP_LOGGER.warning("plan_cache_read_failed type=%s", type(exc).__name__)
    return None, []


def save(batch):
    if not batch.owner or batch.model_digest in ("", "unknown"):
        return
    try:
        with connect() as db:
            db.execute("""INSERT INTO job_cache (batch,cache_key,plan,query_vectors)
                SELECT id,%s,%s,%s FROM analysis_batches WHERE owner=%s AND id=%s
                ON CONFLICT (batch) DO UPDATE SET query_vectors=EXCLUDED.query_vectors""",
                (cache_key(batch), Jsonb(batch.plan.model_dump()), Jsonb(batch.query_vectors),
                 batch.owner, batch.batch_id))
    except Exception as exc:
        APP_LOGGER.warning("plan_cache_write_failed type=%s", type(exc).__name__)
