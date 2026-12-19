-- Run daily using the maintenance role. Candidate rows cascade with their batch.
DELETE FROM analysis_batches WHERE created < now() - interval '90 days';
DELETE FROM user_sessions WHERE expires_at <= now();
DELETE FROM auth_attempts WHERE expires_at <= now();
