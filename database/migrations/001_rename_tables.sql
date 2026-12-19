-- Run transactionally before schema.sql. Refuse ambiguous dual-table installations.
DO $$
DECLARE pair text[];
BEGIN
  FOREACH pair SLICE 1 IN ARRAY ARRAY[
    ['matcher_users','users'], ['matcher_sessions','user_sessions'],
    ['matcher_batches','analysis_batches'], ['matcher_candidates','candidates']]
  LOOP
    IF to_regclass(pair[1]) IS NOT NULL THEN
      IF to_regclass(pair[2]) IS NOT NULL THEN
        RAISE EXCEPTION 'Both % and % exist; reconcile their data before migration', pair[1], pair[2];
      END IF;
      EXECUTE format('ALTER TABLE %I RENAME TO %I', pair[1], pair[2]);
    END IF;
  END LOOP;
END $$;
