from uuid import uuid4

from psycopg.types.json import Jsonb
from app.db.connection import connect


def start_batch(owner, job, filenames):
    batch = uuid4().hex
    with connect() as db:
        # The caller owns the account lock. Any older pending rows are abandoned.
        db.execute("""UPDATE candidates SET error='Interrupted. Re-upload to retry.'
                      WHERE report IS NULL AND error IS NULL AND batch IN
                      (SELECT id FROM analysis_batches WHERE owner=%s)""", (owner,))
        db.execute("INSERT INTO analysis_batches(id,owner,job) VALUES (%s,%s,%s)", (batch,owner,job))
        with db.cursor() as cursor:
            cursor.executemany("INSERT INTO candidates(batch,position,filename) VALUES (%s,%s,%s)",
                              [(batch,i,name) for i,name in enumerate(filenames)])
    return batch


def save_candidate(owner, batch, index, report, error):
    with connect() as db:
        updated = db.execute("""UPDATE candidates c SET report=%s,error=%s FROM analysis_batches b
            WHERE b.id=c.batch AND b.owner=%s AND c.batch=%s AND c.position=%s""",
            (Jsonb(report) if report is not None else None,error,owner,batch,index))
        if updated.rowcount != 1:
            raise LookupError("Candidate unavailable.")


def history(owner):
    with connect() as db:
        return db.execute("SELECT id,created,job FROM analysis_batches WHERE owner=%s ORDER BY created DESC,id",
                          (owner,)).fetchall()


def candidates(owner, batch):
    with connect() as db:
        return db.execute("""SELECT c.*,
            CASE WHEN c.report IS NOT NULL THEN 'completed'
                 WHEN c.error IS NOT NULL THEN 'failed'
                 WHEN EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory'
                    AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
                    AND objsubid=1 AND classid::bigint=(b.owner >> 32)
                    AND objid::bigint=(b.owner & 4294967295) AND granted) THEN 'processing'
                 ELSE 'interrupted' END AS status FROM candidates c JOIN analysis_batches b ON c.batch=b.id
            WHERE b.owner=%s AND b.id=%s ORDER BY c.position""", (owner,batch)).fetchall()


def delete_batch(owner, batch_id):
    with connect() as db:
        lock = db.execute("SELECT pg_try_advisory_xact_lock(%s::bigint) AS ok", (owner,)).fetchone()
        if lock is None or not lock["ok"]:
            return None
        result = db.execute("DELETE FROM analysis_batches WHERE owner=%s AND id=%s", (owner, batch_id))
        return result.rowcount == 1


def interrupt_pending(owner, batch, reason):
    with connect() as db:
        db.execute("""UPDATE candidates c SET error=%s FROM analysis_batches b
                      WHERE b.id=c.batch AND b.owner=%s AND c.batch=%s
                      AND c.report IS NULL AND c.error IS NULL""", (reason, owner, batch))


def candidate_report(owner, batch, position):
    with connect() as db:
        row = db.execute("""SELECT report FROM candidates c JOIN analysis_batches b ON c.batch=b.id
                            WHERE b.owner=%s AND c.batch=%s AND c.position=%s""",
                         (owner, batch, position)).fetchone()
        return row["report"] if row else None
