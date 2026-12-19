"""Run with TEST_DATABASE_URL pointing to an isolated PostgreSQL test database."""
import os
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient
from app.main import app
from schemas.responses import MatchResponse
from schemas.evidence import Assessment, Assessments, Requirement, RequirementPlan


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "requires a disposable PostgreSQL database")
class AccountIntegration(unittest.TestCase):
    def setUp(self):
        url = os.environ["TEST_DATABASE_URL"]
        schema = "test_" + uuid4().hex
        self.admin = psycopg.connect(url, autocommit=True)
        self.addCleanup(self.admin.close)
        self.admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        self.addCleanup(self.admin.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        env = patch.dict(os.environ, DB_DSN=make_conninfo(url, options=f"-c search_path={schema}"))
        env.start()
        self.addCleanup(env.stop)
        self.admin.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
        self.admin.execute(Path("database/schema.sql").read_bytes())
        self.admin.execute(Path("database/migrations/004_job_cache.sql").read_bytes())
        self.client = TestClient(app)

    def account(self, name):
        credentials = {"username":name, "password":"integration password"}
        response = self.client.post("/api/accounts/register",json=credentials)
        self.assertEqual(response.status_code,201,response.text)
        code = response.json()["recovery_code"]
        token = self.client.post("/api/accounts/login",json=credentials).json()["access_token"]
        return {"Authorization":"Bearer "+token}, code

    def test_cosine_top_three_and_account_isolation(self):
        from app.db import history, vectors
        self.admin.execute(Path("database/migrations/002_resume_vectors.sql").read_bytes())
        self.admin.execute(Path("database/migrations/003_vector_metadata.sql").read_bytes())
        metadata = dict(resume_id=uuid4(), version="mock", annotations=[{}]*4)
        owners = [self.admin.execute("INSERT INTO users(username,salt,password_hash) VALUES (%s,%s,%s) RETURNING id",
                                     (name, b"test", b"test")).fetchall()[0][0] for name in ("alice","bob")]
        batch = history.start_batch(owners[0], "Python", ["sample.pdf"])
        hits = vectors.search(owners[0], batch, 0, "key", [[-1,0],[1,0],[1,1],[0,1]], [[1,0],[-1,0]], **metadata)
        self.assertEqual(set(hits), {(0,1),(0,2),(0,3),(1,0),(1,3),(1,2)})
        self.assertTrue(vectors.cached(owners[0], "key", 4))
        self.assertFalse(vectors.cached(owners[1], "key", 4))
        with self.assertRaises(LookupError):
            vectors.search(owners[1], batch, 0, "key", None, [[1,0]], **metadata)

    def test_metadata_recovers_low_ranked_passages(self):
        from app.db import history, vectors
        from src.pipeline.metadata import describe, intent
        for name in ("002_resume_vectors", "003_vector_metadata"):
            self.admin.execute(Path(f"database/migrations/{name}.sql").read_bytes())
        owner = self.admin.execute("INSERT INTO users(username,salt,password_hash) VALUES (%s,%s,%s) RETURNING id",
                                   ("metadata", b"x", b"x")).fetchall()[0][0]
        batch = history.start_batch(owner, "Engineer", ["resume.pdf"])
        lines = ["Skills", "Cloud", "Web", "B.Tech Computer Science", "2 years of experience",
                 "5+ years of professional experience", "Certifications: AWS", "Projects: API"]
        rid, annotations = describe(owner, lines)
        queries = ["Bachelor degree", "5 years of experience", "AWS certified", "API"]
        hits = vectors.search(owner, batch, 0, "meta", [[1,0]]*3 + [[0,1]]*5,
                              [[1,0]]*4, resume_id=rid, version="test", annotations=annotations,
                              preferences=[intent(q) for q in queries])
        for q in range(4):
            self.assertTrue(all((q,p) in hits for p in range(3)))
        self.assertEqual({p for q,p in hits if q==0}, {0,1,2,3})
        self.assertGreater(hits[1,5][0], hits[1,4][0])
        self.assertIn((2,6), hits)
        self.assertIn((3,7), hits)

    def test_vector_reuse_and_rematch(self):
        from evaluation.match_quality import document
        from src.ingestion.loader import DOCX_CONTENT_TYPE
        from types import SimpleNamespace
        from contextlib import ExitStack

        migration = Path("database/migrations/002_resume_vectors.sql").read_bytes()
        self.admin.execute(migration)
        self.admin.execute(migration)
        for _ in range(2):
            self.admin.execute(Path("database/migrations/003_vector_metadata.sql").read_bytes())
        first, _ = self.account("vectoruser")
        other, _ = self.account("otheruser")
        text = "Built and maintained production Kubernetes clusters.\nTuned PostgreSQL indexes for reporting."
        with ExitStack() as stack:
            stack.enter_context(patch("src.pipeline.tracing.enabled", return_value=True))
            client = stack.enter_context(patch("langsmith.run_trees.get_cached_client")).return_value
            started, finished = client.create_run, client.update_run
            embed = None
            if not os.getenv("TEST_LIVE_OLLAMA"):
                from schemas.parse_resume import StructuralMetadata
                from src.pipeline.workflow import Edits
                layout = StructuralMetadata(layout_type="single-column",has_tables=False,
                    has_bullet_points=False,section_density="low",parsing_confidence="high")
                stack.enter_context(patch("src.ingestion.parser.parse_resume", return_value={"structural_metadata":layout}))
                provider = stack.enter_context(patch("src.llm.ollama.OllamaProvider"))
                async def answer(messages, response_format):
                    if response_format is RequirementPlan:
                        term = "PostgreSQL" if "PostgreSQL" in messages[1]["content"] else "Container orchestration"
                        return RequirementPlan(requirements=[Requirement(line=0, term=term, priority="required")])
                    if response_format is Assessments:
                        return Assessments(decisions=[Assessment(requirement=0, passage=0, status="demonstrated")])
                    return Edits(rewrite_suggestions=[])
                provider.return_value.agenerate = answer
                stack.enter_context(patch("ollama.Client.list", return_value=SimpleNamespace(
                    models=[SimpleNamespace(model="nomic-embed-text:latest",digest="test")])))
                def fake_embed(model, input, truncate, options):
                    return SimpleNamespace(embeddings=[[1.,0.] if "PostgreSQL" in t else [0.,1.] for t in input])
                embed = stack.enter_context(patch("ollama.Client.embed", side_effect=fake_embed))
            response = self.client.post("/api/match", headers=first,
                files={"resume_file": ("candidate.docx", document(text), DOCX_CONTENT_TYPE)},
                data={"job_description":"Required: Container orchestration"})
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()
            self.assertEqual(report["versions"]["retrieval"], "hybrid-new", report)
            self.assertEqual(report["match_score"], 100, report)
            source = self.client.get("/api/batches",headers=first).json()[0]["id"]
            path = "/api/batches/" + source
            data = {"job_description":"Required: PostgreSQL"}
            self.assertEqual(self.client.post(path+"/rematch",headers=other,data=data).status_code,404)
            result = self.client.post(path+"/rematch",headers=first,data=data)
            target = "/api/batches/" + result.json()["id"]
            second = self.client.get(target,headers=first).json()[0]["report"]
            self.assertEqual(second["versions"]["retrieval"], "hybrid-cache", second)
            self.assertEqual(second["match_score"], 100, second)
            if embed is not None:
                self.assertEqual(embed.call_count, 3)
            names = [call.kwargs["name"] for call in started.call_args_list]
            for expected in ("Resume matching batch", "Extract resume", "Load saved extraction",
                             "Embed resume", "Metadata and cosine search", "Assess evidence",
                             "Calculate coverage", "Save candidate"):
                self.assertIn(expected, names)
            self.assertEqual(names.count("Embed resume"), 1)
            self.assertNotIn("Generate rewrites", names)
            self.assertEqual(started.call_count, finished.call_count)
            self.assertEqual(len({call.kwargs["trace_id"] for call in started.call_args_list}), 2)
            for secret in ("Kubernetes", "Container orchestration", "candidate.docx", "vectoruser"):
                self.assertNotIn(secret, str((started.call_args_list, finished.call_args_list)))
            rewrite_path = target + "/candidates/0/rewrites"
            self.assertTrue(second["rewrites_pending"])
            self.assertEqual(self.client.post(rewrite_path, headers=other).status_code, 404)
            self.assertEqual(self.client.post(rewrite_path, headers=first).status_code, 200)
            updated = self.client.get(target, headers=first).json()[0]["report"]
            self.assertFalse(updated["rewrites_pending"])
            self.assertEqual(second["evidence"], updated["evidence"])
            stats = self.admin.execute("""SELECT count(DISTINCT candidate_id), count(DISTINCT resume_id),
                    count(DISTINCT chunk_id), count(DISTINCT embedding_version),
                    count(DISTINCT metadata->>'source_text')
                    FROM resume_chunks JOIN resume_vector_refs USING(owner,cache_key)""").fetchone()
            self.assertEqual(stats, (2,1,2,1,2))
            self.assertEqual(self.client.delete(path,headers=first).status_code,204)
            count = "SELECT count(*) FROM resume_chunks"
            self.assertEqual(self.admin.execute(count).fetchall()[0][0], 2)
            self.assertEqual(self.client.delete(target,headers=first).status_code,204)
            self.assertEqual(self.admin.execute(count).fetchall()[0][0], 0)

    def test_job_cache_and_parallel_positions(self):
        from app.db import history, jobs
        from src.pipeline.state import BatchRequirements
        import asyncio
        headers, _ = self.account("parallel")
        owner = self.client.get("/api/accounts/me", headers=headers).json()["id"]
        batch = history.start_batch(owner, "SQL", ["a.pdf"])
        plan = RequirementPlan(requirements=[Requirement(line=0,term="SQL",priority="required")])
        state = BatchRequirements("SQL", owner=owner, batch_id=batch, model_digest="chat",
                                  plan=plan, embedding_version="embed", query_vectors=[[0.1,0.2]])
        jobs.save(state)
        self.assertEqual(jobs.load(state), (plan, [[0.1,0.2]]))
        from dataclasses import replace
        for changes in [dict(owner=owner+1), dict(job="Python"), dict(model_digest="new"),
                        dict(embedding_version="changed")]:
            self.assertEqual(jobs.load(replace(state, **changes)), (None, []))
        history.delete_batch(owner, batch)
        self.assertEqual(jobs.load(state), (None, []))

        async def analyze(upload, job, position):
            await asyncio.sleep(0.04 if position == 0 else 0)
            return MatchResponse(match_score=position, summary=upload.filename)
        with patch("app.api.matcher.analyze", side_effect=analyze):
            result = self.client.post("/api/batches", headers=headers, data={"job_description":"SQL"},
                files=[("files",(f"{i}.pdf", b"mock", "application/pdf")) for i in range(3)])
        rows = history.candidates(owner, result.json()["id"])
        self.assertEqual([(r["filename"],r["report"]["match_score"]) for r in rows],
                         [(f"{i}.pdf",i) for i in range(3)])

    def test_on_demand_rewrites(self):
        from app.db import history
        headers, _ = self.account("writer")
        owner = self.client.get("/api/accounts/me", headers=headers).json()["id"]
        batch = history.start_batch(owner, "SQL", ["a.pdf"])
        history.save_candidate(owner, batch, 0, dict(match_score=81, extracted_text="Utilized SQL",
                               rewrites_pending=True), None)
        path = f"/api/batches/{batch}/candidates/0/rewrites"
        with patch("src.pipeline.workflow.generate_rewrites", side_effect=TimeoutError):
            self.assertEqual(self.client.post(path, headers=headers).status_code, 503)
        saved = history.candidate_report(owner, batch, 0)
        if saved is None:
            self.fail("Missing saved report")
        self.assertTrue(saved["rewrites_pending"])
        self.assertEqual(saved["match_score"], 81)
        with patch("src.pipeline.workflow.generate_rewrites", return_value=dict(
                   rewrites_pending=False,rewrite_suggestions=[],rejected_rewrites=0)) as generate:
            for _ in range(2):
                self.assertEqual(self.client.post(path, headers=headers).status_code, 200)
            generate.assert_awaited_once()

    def test_interrupted_and_active_batches(self):
        from app.api.security import analysis_slot
        from app.db import history

        headers, _ = self.account("batchowner")
        self.assertEqual(self.admin.execute("SELECT sum(attempts) FROM auth_attempts").fetchall()[0][0], 0)
        owner = self.client.get("/api/accounts/me", headers=headers).json()["id"]
        with analysis_slot(owner):
            batch = history.start_batch(owner, "Python", ["one.pdf"])
            path = "/api/batches/" + batch
            self.assertEqual(self.client.get(path, headers=headers).json()[0]["status"], "processing")
            self.assertEqual(self.client.delete(path, headers=headers).status_code, 409)
        self.assertEqual(self.client.get(path, headers=headers).json()[0]["status"], "interrupted")
        with patch("app.api.matcher.analyze", side_effect=TimeoutError):
            response = self.client.post("/api/match", headers=headers,
                files={"resume_file": ("one.pdf", b"fixture", "application/pdf")},
                data={"job_description": "Python"})
        self.assertEqual(response.status_code, 504)
        self.assertEqual(self.client.delete(path, headers=headers).status_code, 204)
        self.assertEqual(self.admin.execute("SELECT error FROM candidates").fetchall()[0][0],
                         "Analysis timed out. Re-upload to retry.")

    def test_sessions_history_and_upgrade(self):
        first, code = self.account("first")
        second, _ = self.account("second")
        with patch("app.api.matcher.analyze", return_value=MatchResponse.model_validate({"match_score":80,"summary":"fixture"})):
            result = self.client.post("/api/match",headers=first,files={"resume_file":("a.pdf",b"fixture","application/pdf")},data={"job_description":"Engineer"})
        self.assertEqual(result.status_code,200,result.text)
        batch = self.client.get("/api/batches",headers=first).json()[0]["id"]
        for current,legacy in [("users","matcher_users"),("user_sessions","matcher_sessions"),("analysis_batches","matcher_batches"),("candidates","matcher_candidates")]:
            self.admin.execute(sql.SQL("ALTER TABLE {} RENAME TO {}").format(sql.Identifier(current), sql.Identifier(legacy)))
        self.admin.execute(Path("database/migrations/001_rename_tables.sql").read_bytes())
        self.admin.execute(Path("database/schema.sql").read_bytes())
        path = "/api/batches/"+batch
        self.assertEqual(self.client.get(path,headers=first).json()[0]["report"]["match_score"],80)
        self.assertEqual(self.client.get("/api/batches",headers=second).json(),[])
        self.assertEqual(self.client.get(path,headers=second).status_code,404)
        self.assertEqual(self.client.delete(path,headers=second).status_code,404)
        self.assertEqual(self.client.delete(path,headers=first).status_code,204)
        data={"username":"first","proof":code,"new_password":"replacement password"}
        self.assertEqual(self.client.post("/api/accounts/recover",json=data).status_code,200)
        self.assertEqual(self.client.post("/api/accounts/recover",json=data).status_code,400)
        self.assertEqual(self.client.get("/api/accounts/me",headers=first).status_code,401)
        self.assertEqual(self.client.post("/api/accounts/logout",headers=second).status_code,204)
        self.assertEqual(self.client.get("/api/accounts/me",headers=second).status_code,401)
