-- One cache entry per originating batch, removed on batch deletion/expiry.
CREATE TABLE IF NOT EXISTS job_cache (
    batch text PRIMARY KEY REFERENCES analysis_batches ON DELETE CASCADE,
    cache_key text NOT NULL,
    plan jsonb NOT NULL,
    query_vectors jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS job_cache_key ON job_cache(cache_key);
