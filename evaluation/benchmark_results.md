# Local matching benchmark

Measured on the same Windows machine with Gemma 3 4B, nomic-embed-text, PostgreSQL 18 and pgvector 0.8.4.
Each run started a fresh local Ollama process and disposable database, uploaded two synthetic DOCX resumes together, then rematched them against the same job.
The job required Kubernetes and preferred PostgreSQL. One resume demonstrated both, the other explicitly negated Kubernetes experience.
The timer covers the matching API request, including extraction, inference and persistence. It excludes server startup, registration, report display and any separately requested edits.
Call counts come from HTTP requests sent to Ollama, including retries.

| Run | Upload seconds | Repeat seconds | Chat calls upload / repeat | Embedding calls upload / repeat |
| --- | ---: | ---: | ---: | ---: |
| Original | 24.487 | 11.331 | 7 / 5 | 3 / 1 |
| Optimized, initial | 13.312 | 3.372 | 3 / 2 | 3 / 0 |
| Optimized, final | 15.664 | 3.649 | 3 / 2 | 3 / 0 |

The final run took 36.0% less time for upload and 67.8% less for repeat matching. Total chat calls dropped from 12 to 5.
Every phase returned 100% and 33%, the expected ranking, four correct requirement labels out of four and no review holds.
The old pipeline generated rewrite suggestions automatically. Optimized runs defer this work until requested.
These are individual measurements on two short resumes. They cannot establish general accuracy, complex PDF layout quality, or throughput for larger batches.

Run python -m evaluation.benchmark with TEST_DATABASE_URL pointing to a disposable PostgreSQL database, pgvector installed and both models available in local Ollama.
