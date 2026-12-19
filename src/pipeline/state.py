"""Shared job plan for every candidate in a batch."""
import asyncio
import threading
from typing import Any
from dataclasses import dataclass, field
from schemas.evidence import RequirementPlan

JOB_LIMIT = 8000
ASSESSMENT_LIMIT = 16000


@dataclass
class BatchRequirements:
    job: str
    lines: list[str] = field(init=False)
    plan: RequirementPlan | None = None
    model_digest: str = ""
    owner: int | None = None
    batch_id: str = ""
    factory: Any = field(default=None, repr=False)
    init_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    query_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    resume_locks: dict[str, threading.Lock] = field(default_factory=dict, repr=False)
    cacheable: bool = False
    query_vectors: list[list[float]] = field(default_factory=list)
    embedding_version: str = ""
    job_truncated: bool = field(init=False)

    def __post_init__(self):
        self.job_truncated = len(self.job) > JOB_LIMIT
        self.lines = [line.strip() for line in self.job[:JOB_LIMIT].splitlines() if line.strip()]
