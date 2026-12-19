# Resume JD Matcher

![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)

The matcher compares submitted resumes with an extracted set of job requirements. Each new report saves the JD quotation, the cited resume passage, the assessment, extraction diagnostics, reviewed text, and the configured model name and component versions. Saved source text is subject to the same account permissions and deletion policy as reports.

## Evidence and ranking

The local model extracts requirements once per uncached job, then assesses each resume independently. Required items count twice as much as preferred items. Only demonstrated items earn points. Literal or curated alias checks, passage IDs and negation checks constrain model judgments. The percentage measures coverage of the extracted requirements. Its relationship to hiring outcomes has not been calibrated. Compare the JD with the evidence table for omitted items, including within partially covered lines.

Reports flagged for incomplete extraction or poor text quality remain available for inspection and are excluded from ranking. Historical reports retain their original scores. Rewrite validation permits a small set of source-preserving wording edits. Other model suggestions are discarded. Account owners should review the passages and exercise independent judgment.

## Select models by stage

Edit the backend .env and restart FastAPI. Existing installations default to local Ollama.
A blank chat model uses the selected provider's default. A blank fallback provider inherits
the assessment provider and, if no fallback model is set, its model as well.

| Stage | Provider setting | Model setting |
| --- | --- | --- |
| Job requirements | JD_EXTRACTION_PROVIDER | JD_EXTRACTION_MODEL |
| Evidence | EVIDENCE_ASSESSMENT_PROVIDER | EVIDENCE_ASSESSMENT_MODEL |
| Full-text reassessment | FALLBACK_PROVIDER | FALLBACK_MODEL |
| Requested rewrites | REWRITE_PROVIDER | REWRITE_MODEL |
| Requirement and resume vectors | EMBEDDING_PROVIDER | EMBEDDING_MODEL |

| Provider | Chat default | Credential | Embeddings |
| --- | --- | --- | --- |
| ollama | OLLAMA_DEFAULT_MODEL | Local server | Yes |
| gemini | GEMINI_DEFAULT_MODEL | GOOGLE_API_KEY | Yes |
| openrouter | OPENROUTER_DEFAULT_MODEL | OPENROUTER_API_KEY | Yes |
| ollama_cloud | OLLAMA_CLOUD_DEFAULT_MODEL | OLLAMA_CLOUD_API_KEY | No |

For example, set JD_EXTRACTION_PROVIDER=gemini and JD_EXTRACTION_MODEL to a structured-output
model ID available to your Google account. Set GOOGLE_API_KEY. Leave other stages local to keep
resume passages on the local inference server. Use a chat model supporting structured JSON for every chat stage.
The fallback can receive the complete resume when retrieved evidence is inconclusive or primary assessment fails.
The assessment provider can also receive full text if retrieval is unavailable. Cloud rewrites receive resume lines.
Cloud embeddings receive job terms and resume passages. Select external services only for data you may send there.

Leave EMBEDDING_PROVIDER blank to retain local OLLAMA_EMBED_MODEL and ignore the old unused EMBEDDING_MODEL.
When setting an explicit embedding provider, set EMBEDDING_MODEL to a compatible embedding model.
Both document and query vectors always use this route. Changing embedding identity generates new vectors on demand.
Cached plans depend on the extraction model and embedding identity. Local models use Ollama content digests.
Cloud identities use provider and model ID, so prefer version-pinned IDs when available.
Matching clients are created on demand and reused for identical routes within a batch.
Startup checks provider names, model settings and required keys. Model availability is checked during use.

## Hybrid retrieval and saved resumes

Install pgvector for the PostgreSQL server version in use. Existing installations can run
`psql -d resume_matcher -v ON_ERROR_STOP=1 -1 -f database/migrations/002_resume_vectors.sql -f database/migrations/003_vector_metadata.sql -f database/migrations/004_job_cache.sql`
with a migration role that can enable the vector extension. Grant the application role SELECT, INSERT and DELETE on resume_chunks and resume_vector_refs. Also grant UPDATE on resume_chunks for metadata upgrades.
The default Ollama embedding model is nomic-embed-text. Override it with OLLAMA_EMBED_MODEL.
Pull the model on the same Ollama server as the chat model.

Choose **Match against another job** in saved history to create a new batch from successful reports with extracted text.
API clients can submit job_description as form data to POST /api/batches/{batch_id}/rematch.
Existing reports are indexed on first reuse. Older incomplete extractions require re-upload.
Repeated uploads share vectors only within the same account and only for identical normalized passages and embedding model versions.
Deleting or expiring the last referencing candidate removes the cached vectors.

Each nonempty extracted line is a passage. For every requirement, PostgreSQL selects the three nearest passages by exact cosine distance within that resume. The matcher adds all keyword and alias hits. Per requirement, a second ranking selects up to two metadata matches.
Degree requirements favor education text, certifications favor certificate sections and applied skills favor projects and work experience.
Duration requirements prioritize explicit years meeting the stated number and retain shorter claims as secondary evidence.
Exact matches come first, with metadata breaking ties. A duration mention may refer to an unrelated skill. Ollama still checks the full claim.
Missing metadata never disqualifies an applicant, and only the original cosine hits qualify for directional semantic substitutions. Ollama checks the original passages and qualifiers.
A short list of directional concept mappings allows specific applied examples such as Kubernetes for container orchestration.
Similarity alone never earns points. Uncertain or missing evidence triggers a full-text assessment when retrieval omitted passages.
If pgvector or the embedding model is unavailable, the report carries a warning and uses the full resume.
Report versions.retrieval records hybrid-new, hybrid-cache or full, with a -full-review suffix for retries.
Requirement vectors and validated plans are cached in job_cache for the lifetime of their originating batch. The database stores passage vectors and references, never original file bytes.

### Inference and caching

Apply migration 004 after the vector migrations and grant the runtime role SELECT, INSERT and UPDATE on job_cache.
The cache is scoped to an account, normalized job lines, plan format, chat model digest and embedding model version.
Incomplete plans and unknown model digests bypass caching. Expiring or deleting the originating batch clears the entry.
Every new match reassesses evidence. The full-text fallback still runs for inconclusive retrieval.
New uploads use deterministic layout estimates. Saved reports retain their original layout metadata.
MATCHER_WORKERS controls per-batch concurrency from 1 to 4, default 2. Use 1 on memory-constrained hosts.

When rewrites_pending is true, POST /api/batches/{batch_id}/candidates/{position}/rewrites
with the bearer token and zero-based candidate position. The first successful request persists validated suggestions.
Subsequent requests return the stored result. Existing completed reports retain their suggestions.

To benchmark, set TEST_DATABASE_URL to a disposable PostgreSQL database with pgvector available
and run python -m evaluation.benchmark with Ollama running. The script creates and drops an isolated schema.
It records elapsed matching time, HTTP calls to Ollama, evidence labels, scores and review holds
for two synthetic DOCX files and a repeat match with the same job. Timing excludes registration and report display.

### Vector metadata

Apply database/migrations/003_vector_metadata.sql after migration 002. Existing vectors receive metadata on first reuse.
Each resume_vector_refs.candidate_id identifies one batch entry. Join resume_vector_refs to resume_chunks on both owner and cache_key.
The resume_id identifies the same normalized text within an account across jobs and models. It does not establish a person's identity.
The chunk_id identifies a stored vector. passage gives the zero-based source position, and embedding_version includes the model digest.
The metadata JSONB contains source_text, a section hint and optional education_text and experience_mentions.
These are text matches, not verified qualifications. Read each number with its source line. No career total is inferred and annotations do not affect scoring.
Source text is retained with the vectors until the last linked entry is deleted, including when subsequent analysis failed.

## Project Structure

```text
app/api/               HTTP endpoints and request authorization
app/services/          Account and session logic
app/db/                PostgreSQL connections and analysis history queries
database/schema.sql    Database schema
database/migrations/   Versioned SQL migrations
database/maintenance/  Retention jobs
frontend/              Streamlit account controls and backend HTTP client
pages/                 Streamlit pages
streamlit_app.py       Streamlit entry point
configs/               Application, database and model settings
schemas/               Structured input and output models
src/ingestion/         PDF and DOCX parsing
src/llm/               Model providers and prompts
src/pipeline/          Evidence assessment and matching
src/reporting/         Ranking and CSV formatting
tests/                 Regression and integration tests
evaluation/            Model quality evaluation
```

## Installation and Setup

1. **Clone the repository**:
   ```bash
   git clone <repository_url>
   cd resume_jd_matcher
   ```

2. **Install dependencies**:
   Ensure you have Python >= 3.11.9 installed.
   ```bash
   uv sync --locked
   ```

3. **Environment Variables**:
   Create a `.env` file in the root directory based on the following template (populate with your actual keys):
   ```env
   APP_NAME=Resume JD Matcher
   APP_VERSION=1.0.0
   OLLAMA_DEFAULT_MODEL=gemma3:4b
   OLLAMA_BASE_URL=http://localhost:11434
   DB_DSN=postgresql://matcher:YOUR_PASSWORD@localhost:5432/resume_matcher
   LANGCHAIN_TRACING_V2=false
   ```

4. **Start Local Ollama**:
   Ensure you have Ollama installed and the local models downloaded.
   ```bash
   ollama serve
   ollama pull nomic-embed-text
   ollama run gemma3:4b
   ```

## Usage Examples

You need to run both the FastAPI backend and the Streamlit frontend.

1. **Start the FastAPI Backend**:
   ```bash
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. **Start the Streamlit UI** (in a new terminal):
   ```bash
   streamlit run streamlit_app.py
   ```

3. **Interact**:
   Open the Streamlit URL provided in the terminal (usually `http://localhost:8501`). Navigate to the "Resume Matcher" page from the sidebar, upload a text-based PDF or DOCX resume, paste the job description, and view the match analysis. Choose Generate rewrite suggestions on a candidate report to request edits.

## Future Work

Based on the current architecture, future work may include:
- Implementing the matching scoring algorithm explicitly (`match_score = 0.5 * skill_overlap + 0.3 * semantic_similarity + 0.2 * experience_alignment`).
- Integrating the vector database (`data/vector_db`) for RAG-based historical resume/JD semantic search.
- Refining the PDF parsing heuristics for highly unconventional resume formats.

## Tech Stack

- **Backend**: FastAPI, Uvicorn, Python 3.11+
- **Frontend**: Streamlit
- **AI / ML**: LangGraph, LangChain, Ollama, OpenRouter, sentence-transformers
- **Data Parsing**: pdfplumber, Pydantic
- **Observability**: LangSmith


## PostgreSQL accounts and history

Create a PostgreSQL database and a role for the app. Set DB_DSN in the backend environment only. For example:

```dotenv
DB_DSN=postgresql://matcher:YOUR_PASSWORD@localhost:5432/resume_matcher
```

From the project directory, apply the schema using a role with permission to create tables in the target database:

```sh
psql -h localhost -U matcher -d resume_matcher -v ON_ERROR_STOP=1 -1 -f database/migrations/001_rename_tables.sql -f database/schema.sql -f database/migrations/002_resume_vectors.sql -f database/migrations/003_vector_metadata.sql -f database/migrations/004_job_cache.sql
```

Run both services in the project environment. Open the matcher page, create an account, then sign in. Each account has its own batches, candidate rankings and exports. Earlier SQLite history has no recorded owners and stays in its original file.

API clients can send JSON with username and password to POST /api/accounts/register and POST /api/accounts/login. Pass the returned access_token as an Authorization: Bearer header on POST /api/match. Sessions expire after eight hours. Use HTTPS when deploying beyond localhost.


The Streamlit process requires only MATCHER_API_URL. Deploy it separately from backend secrets. FastAPI derives account ownership from the bearer session for matching, history reads and deletion. Downloads use the authenticated report response. Direct matches and UI batches both create saved history.

Registration returns a one-time displayed recovery code. Save it outside the app. Password changes require the current password; recovery requires the saved code. Both rotate the recovery code and invalidate all sessions. Existing accounts can obtain their first code by changing their password. POST /api/accounts/logout revokes the current token. Failed account attempts have ten-minute limits of 15 per username and 100 per connecting host. For shared Streamlit deployments set the same private random MATCHER_PROXY_TOKEN in both server environments to separate browser sessions behind the frontend. Keep this token out of browser code. PostgreSQL advisory locks allow one active analysis per account and four across workers.

Use a migration role for DDL and a separate runtime role with table DML and sequence usage privileges. The rename migration preserves existing rows and refuses ambiguous installations with both names present. Application logs record references, timing and error categories. Configure proxies and process managers to omit request bodies, authorization headers, recovery codes and diagnostic tracebacks from production logs.

Schedule database/maintenance/retention.sql daily for a 90-day report lifetime. Configure backup expiry separately (recommended maximum 30 days), restrict backup access, and reapply retention and deletion records after restore before reopening access. Batch deletion immediately removes live candidate rows. Database maintenance and backup schedules are deployment responsibilities.

## Analysis limits and recovery

Local Ollama requires no cloud credentials. Copy .env.example and configure PostgreSQL before signing in.
Jobs accept 8,000 characters and resumes accept 16,000 extracted characters. Longer inputs must be shortened.
Defaults are 25 uploads, 10 MiB per file, 40 MiB total, 8 MiB expanded DOCX body, 20 PDF pages and 30 seconds for parsing.
Override byte, page and parsing limits with MATCHER_FILE_BYTES, MATCHER_BATCH_BYTES, MATCHER_XML_BYTES, MATCHER_PAGES and MATCHER_PARSE_SECONDS.
Requests allow an additional 1 MiB for multipart framing. Analysis allows five minutes per candidate within a 25 minute batch budget.
History shows progress and interrupted uploads. Retry by uploading originals with the saved job in a new batch. Re-upload all candidates together for a comparable ranking.
Deletion pauses during account analysis. Failed rewrites can be retried without rerunning scoring.

## LangSmith workflow traces

Set LANGSMITH_TRACING=true, LANGSMITH_API_KEY and LANGSMITH_PROJECT in the backend environment.
Legacy LANGCHAIN_TRACING_V2, LANGCHAIN_API_KEY and LANGCHAIN_PROJECT settings are supported.
Set LANGSMITH_TRACING=false to disable trace export. Restart the backend after changing settings.

A batch trace groups candidate analysis and persistence. Expand each candidate for extraction or saved text reuse,
requirement planning, cache hits, embeddings, metadata retrieval, assessment, fallback and scoring. Requested rewrites have separate traces.
The plan and query embeddings are shared, so those stages run only when needed.
Automatic prompt capture stays disabled. Explicit spans send timings, counts, score totals, review flags and exception types.
They exclude documents, filenames, identifiers, prompts, embeddings and model responses.
