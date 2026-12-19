-- Apply after schema.sql. No changes to existing reports or candidate columns.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS resume_chunks (
    owner bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    cache_key text NOT NULL,
    passage integer NOT NULL,
    embedding vector NOT NULL,
    PRIMARY KEY (owner, cache_key, passage)
);
CREATE TABLE IF NOT EXISTS resume_vector_refs (
    batch text NOT NULL,
    position integer NOT NULL,
    owner bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    cache_key text NOT NULL,
    PRIMARY KEY (batch, position),
    FOREIGN KEY (batch, position) REFERENCES candidates ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS resume_refs_key ON resume_vector_refs(owner, cache_key);

CREATE OR REPLACE FUNCTION release_resume_vectors() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT FROM resume_vector_refs WHERE owner=OLD.owner AND cache_key=OLD.cache_key) THEN
        DELETE FROM resume_chunks WHERE owner=OLD.owner AND cache_key=OLD.cache_key;
    END IF;
    RETURN OLD;
END $$;
CREATE OR REPLACE TRIGGER release_vectors AFTER DELETE ON resume_vector_refs
FOR EACH ROW EXECUTE FUNCTION release_resume_vectors();
