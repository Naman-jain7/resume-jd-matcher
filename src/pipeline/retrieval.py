"""Generate passage vectors once and share query vectors across a batch."""
import hashlib
import json
import math
import threading

from app.db import vectors, jobs
from src.pipeline.tracing import stage
from src.pipeline.metadata import describe, intent


def embed(client, route, texts, *, query=False):
    result = []
    for start in range(0, len(texts), 32):
        inputs = texts[start:start+32]
        if route.provider == "ollama":
            prefix = "search_query: " if query else "search_document: "
            values = client.embed(model=route.model, input=[prefix + text for text in inputs],
                                  truncate=False, options={"num_gpu": 0}).embeddings
        elif route.provider == "gemini":
            task = "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT"
            values = client.embed_documents(inputs, task_type=task)
        elif route.provider == "openrouter":
            response = client.embeddings.create(model=route.model, input=inputs, encoding_format="float")
            values = [row.embedding for row in sorted(response.data, key=lambda row: row.index)]
        else:
            raise ValueError("Unsupported embedding provider")
        if len(values) != len(inputs) or any(not v or not math.isfinite(math.hypot(*v))
                                            or not math.hypot(*v) for v in values):
            raise ValueError("Invalid embedding response")
        result.extend(values)
    return result


def retrieve(batch, passages, client, route, position):
    if not batch.embedding_version or not passages or not batch.plan.requirements:
        raise ValueError("Missing model or input")
    key = hashlib.sha256(json.dumps(["lines-v1", batch.embedding_version, passages],
                                    ensure_ascii=False).encode()).hexdigest()
    # Serialize duplicate uploads only. Distinct resumes can embed concurrently.
    with batch.query_lock:
        lock = batch.resume_locks.setdefault(key, threading.Lock())
    with lock:
        return search_resume(batch, passages, client, route, position, key)


def search_resume(batch, passages, client, route, position, key):
    with stage("Embedding cache lookup", passages=len(passages)) as metrics:
        hit = vectors.cached(batch.owner, key, len(passages))
        metrics["cache_hit"] = hit
    with batch.query_lock:
        if not batch.query_vectors:
            with stage("Embed requirements", "embedding", count=len(batch.plan.requirements)):
                batch.query_vectors = embed(client, route, [req.term for req in batch.plan.requirements], query=True)
            if batch.cacheable:
                jobs.save(batch)
    chunks = None
    if not hit:
        with stage("Embed resume", "embedding", count=len(passages)):
            chunks = embed(client, route, passages)
    resume_id, annotations = describe(batch.owner, passages)
    with stage("Metadata and cosine search", "retriever") as metrics:
        pairs = vectors.search(batch.owner, batch.batch_id, position, key, chunks, batch.query_vectors,
                           resume_id=resume_id, version=batch.embedding_version, annotations=annotations,
                           preferences=[intent(req.term) for req in batch.plan.requirements])
        metrics["metadata_hits"] = sum(priority > 0 for priority, _ in pairs.values())
        metrics["additional_hits"] = sum(rank > 3 for _, rank in pairs.values())
    return pairs, hit
