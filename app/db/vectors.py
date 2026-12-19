"""Account-scoped exact cosine search over one resume at a time."""
import json
from psycopg.types.json import Jsonb
from app.db.connection import connect


def cached(owner, key, count):
    with connect() as db:
        row = db.execute("""SELECT count(*) AS n FROM resume_chunks
                            WHERE owner=%s AND cache_key=%s""", (owner, key)).fetchone()
        return row is not None and row["n"] == count


def search(owner, batch, position, key, vectors, queries, *, resume_id, version, annotations, preferences=None):
    with connect() as db:
        linked = db.execute("""INSERT INTO resume_vector_refs(batch,position,owner,cache_key)
            SELECT c.batch,c.position,b.owner,%s FROM candidates c
            JOIN analysis_batches b ON b.id=c.batch
            WHERE b.owner=%s AND c.batch=%s AND c.position=%s""", (key, owner, batch, position))
        if linked.rowcount != 1:
            raise LookupError("Candidate unavailable.")
        if vectors is not None:
            with db.cursor() as cursor:
                cursor.executemany("""INSERT INTO resume_chunks
                    (owner,cache_key,passage,embedding,resume_id,embedding_version,metadata)
                    VALUES (%s,%s,%s,%s::vector,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    [(owner, key, i, json.dumps(v, allow_nan=False), resume_id, version, Jsonb(item))
                     for i, (v, item) in enumerate(zip(vectors, annotations, strict=True))])
        else:
            # Upgrade legacy caches on reuse without regenerating embeddings.
            db.execute("""UPDATE resume_chunks SET resume_id=%s, embedding_version=%s,
                          metadata=%s::jsonb -> passage
                          WHERE owner=%s AND cache_key=%s AND metadata IS NULL""",
                       (resume_id, version, Jsonb(annotations), owner, key))
        # Keep the original cosine hits. A second ranking adds evidence outside
        # that shortlist without treating missing metadata as disqualification.
        intents = preferences or [(None, None)] * len(queries)
        rows = db.execute("""WITH distances AS (
            SELECT q.id, c.passage, c.embedding <=> q.value::vector AS distance,
                CASE
                  WHEN q.kind='education' AND c.metadata ? 'education_text' THEN 1
                  WHEN q.kind='certifications' AND c.metadata->>'section'='certifications' THEN 1
                  WHEN q.kind='duration' AND c.metadata ? 'experience_mentions' THEN
                    CASE WHEN EXISTS (
                        SELECT FROM jsonb_array_elements(c.metadata->'experience_mentions') m
                        WHERE (m->>'years')::float >= q.years
                    ) THEN 2 ELSE 1 END
                  WHEN q.kind='applied' AND c.metadata->>'section' IN ('experience','projects') THEN 1
                  ELSE 0
                END AS priority
            FROM unnest(%s::text[], %s::text[], %s::float8[]) WITH ORDINALITY AS q(value,kind,years,id)
            CROSS JOIN resume_chunks c
            WHERE c.owner=%s AND c.cache_key=%s AND c.resume_id=%s AND c.embedding_version=%s
        ), ranked AS (
            SELECT *, row_number() OVER (PARTITION BY id ORDER BY distance, passage) AS nearest,
                row_number() OVER (PARTITION BY id ORDER BY priority DESC, distance, passage) AS targeted
            FROM distances
        )
        SELECT id, passage, priority, nearest FROM ranked
        WHERE nearest <= 3 OR (priority > 0 AND targeted <= 2)""",
            ([json.dumps(v, allow_nan=False) for v in queries],
             [kind for kind, _ in intents], [years for _, years in intents],
             owner, key, resume_id, version)).fetchall()
        if not rows:
            raise LookupError("No passages available.")
        return {(row["id"] - 1, row["passage"]): (row["priority"], row["nearest"]) for row in rows}
