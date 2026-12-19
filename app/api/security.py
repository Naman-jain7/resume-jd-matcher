import os
import secrets
from contextlib import contextmanager
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.db.connection import connect
from app.services.accounts import digest, identity

bearer = HTTPBearer(auto_error=False)


def session(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    user = identity(credentials.credentials) if credentials else None
    if not user:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    return user


@contextmanager
def limit_attempts(request, username):
    source = request.client.host if request.client else "unknown"
    # Only a configured frontend can attest to a browser session behind a shared host.
    secret = os.getenv("MATCHER_PROXY_TOKEN")
    browser = request.headers.get("X-Matcher-Session", "")
    if secret and browser and secrets.compare_digest(request.headers.get("X-Matcher-Proxy", "").encode(), secret.encode()):
        source += "/" + browser
    reservations = []
    with connect() as db:
        db.execute("DELETE FROM auth_attempts WHERE expires_at <= now()")
        for key, maximum in [(f"source/{source}", 100), (f"user/{username.strip().lower()}", 15)]:
            row = db.execute("""INSERT INTO auth_attempts VALUES (%s,now()+interval '10 minutes',1)
                ON CONFLICT(bucket) DO UPDATE SET attempts=auth_attempts.attempts+1 RETURNING attempts, expires_at""",
                (digest(key),)).fetchone()
            if row is None:
                raise RuntimeError("Rate-limit update returned no row.")
            reservations.append((digest(key), row["expires_at"]))
            if row["attempts"] > maximum:
                raise HTTPException(429, "Too many attempts. Try again later.", headers={"Retry-After":"600"})

    # Reserve before verification to count concurrent requests. Keep only failures.
    yield
    with connect() as db:
        for bucket, expiry in reservations:
            db.execute("""UPDATE auth_attempts SET attempts=attempts-1
                          WHERE bucket=%s AND expires_at=%s""", (bucket, expiry))


@contextmanager
def analysis_slot(owner):
    # Session locks are released even if the worker loses its connection.
    with connect() as db:
        db.autocommit = True
        def acquire(key):
            row = db.execute("SELECT pg_try_advisory_lock(%s::bigint) AS ok", (key,)).fetchone()
            return row is not None and row["ok"]
        if not acquire(owner) or not any(acquire(-slot) for slot in range(1, 5)):
            raise HTTPException(429, "Analysis capacity reached.", headers={"Retry-After":"10"})
        yield
