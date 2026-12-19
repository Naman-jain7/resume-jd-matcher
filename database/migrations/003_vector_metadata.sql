-- One candidate entry per batch position. Reused resumes share their chunk IDs.
ALTER TABLE resume_vector_refs
    ADD COLUMN IF NOT EXISTS candidate_id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE;
ALTER TABLE resume_chunks
    ADD COLUMN IF NOT EXISTS chunk_id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    ADD COLUMN IF NOT EXISTS resume_id uuid,
    ADD COLUMN IF NOT EXISTS embedding_version text,
    ADD COLUMN IF NOT EXISTS metadata jsonb;
CREATE INDEX IF NOT EXISTS chunks_resume ON resume_chunks(owner, resume_id);
