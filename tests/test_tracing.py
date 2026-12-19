import asyncio
import unittest
from unittest.mock import patch
from langsmith.run_trees import RunTree
from src.pipeline.tracing import stage, workflow


class TraceTests(unittest.IsolatedAsyncioTestCase):
    async def test_nested_redacted_runs(self):
        posted = []
        finished = []

        def worker():
            with stage("Search", "retriever", passages=4) as counts:
                counts["selected"] = 2

        @workflow("Example batch")
        async def execute(secret):
            await asyncio.to_thread(worker)
            with stage("Assessment", "llm"):
                raise ValueError(secret)

        with patch("src.pipeline.tracing.enabled", return_value=True), \
             patch.object(RunTree, "post", lambda run: posted.append(run)), \
             patch.object(RunTree, "patch", lambda run: finished.append(run)):
            with self.assertRaises(ValueError):
                await execute("private resume")
        root, child, failure = posted
        self.assertEqual(child.parent_run_id, root.id)
        self.assertEqual(child.outputs, {"selected": 2})
        self.assertEqual(failure.error, "ValueError")
        self.assertEqual(len(finished), 3)
        for run in finished:
            self.assertNotIn("private resume", str((run.inputs, run.outputs, run.error)))

    async def test_trace_outage_is_nonfatal(self):
        with patch("src.pipeline.tracing.enabled", return_value=True), \
             patch.object(RunTree, "post", side_effect=ConnectionError):
            with stage("Test") as counts:
                counts["processed"] = 1
        self.assertEqual(counts["processed"], 1)
