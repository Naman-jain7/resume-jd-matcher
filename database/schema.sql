-- Active: 1783022049320@@127.0.0.1@5433@resume_jd_matcher
CREATE TABLE IF NOT EXISTS users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL UNIQUE,
    salt bytea NOT NULL,
    password_hash bytea NOT NULL
);
CREATE TABLE IF NOT EXISTS user_sessions (
    digest bytea PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_batches (
    id text PRIMARY KEY,
    owner bigint NOT NULL REFERENCES users ON DELETE CASCADE,
    created timestamptz NOT NULL DEFAULT now(),
    job text NOT NULL
);
CREATE INDEX IF NOT EXISTS batches_owner_created ON analysis_batches(owner, created DESC);
CREATE TABLE IF NOT EXISTS candidates (
    batch text NOT NULL REFERENCES analysis_batches ON DELETE CASCADE,
    position integer NOT NULL,
    filename text NOT NULL,
    report jsonb,
    error text,
    PRIMARY KEY(batch, position)
);
ALTER TABLE users ADD COLUMN IF NOT EXISTS recovery_hash bytea;
CREATE TABLE IF NOT EXISTS auth_attempts (
    bucket bytea PRIMARY KEY,
    expires_at timestamptz NOT NULL,
    attempts integer NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_attempts_expiry ON auth_attempts(expires_at);
CREATE INDEX IF NOT EXISTS session_expiry ON user_sessions(expires_at);
