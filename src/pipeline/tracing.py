"""Explicit LangSmith runs. Automatic prompt capture stays disabled."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import os

from langsmith import tracing_context
from langsmith.run_trees import RunTree
from langsmith.client import RUN_TYPE_T
from src.utils.logger import APP_LOGGER

_parent: ContextVar[RunTree | None] = ContextVar("matcher_span", default=None)


def enabled():
    flag = os.getenv("LANGSMITH_TRACING", os.getenv("LANGCHAIN_TRACING_V2", "false"))
    return flag.lower() in {"1", "true"} and bool(
        os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY"))


@contextmanager
def stage(name: str, kind: RUN_TYPE_T = "chain", **counts):
    """Only accept caller-selected operational metrics, never function arguments."""
    outputs = {}
    parent = _parent.get()
    run = None
    if parent is not None or enabled():
        try:
            run = (parent.create_child(name, run_type=kind, inputs=counts)
                   if parent is not None else RunTree(name=name, run_type=kind, inputs=counts))
            run.post()
        except Exception:
            APP_LOGGER.warning("trace_start_failed stage=%s", name)
            run = None
    token = _parent.set(run)
    error = None
    try:
        yield outputs
    except BaseException as exc:
        error = type(exc).__name__
        raise
    finally:
        _parent.reset(token)
        if run is not None:
            try:
                run.end(outputs=outputs, error=error)
                run.patch()
            except Exception:
                APP_LOGGER.warning("trace_finish_failed stage=%s", name)


def workflow(name):
    def decorate(fn):
        @wraps(fn)
        async def wrapped(*args, **kwargs):
            with tracing_context(enabled=False), stage(name):
                return await fn(*args, **kwargs)
        return wrapped
    return decorate
