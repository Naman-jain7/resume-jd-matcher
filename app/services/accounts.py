import hashlib
import hmac
import re
import secrets

from app.db.connection import connect


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def register(username, password):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,64}", username):
        raise ValueError("Use 3 to 64 letters, digits, periods, underscores or hyphens.")
    validate_password(password)
    recovery = secrets.token_urlsafe(32)
    salt = secrets.token_bytes(16)
    with connect() as db:
        saved = db.execute("INSERT INTO users(username,salt,password_hash,recovery_hash) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",
                           (username,salt,password_hash(password,salt),digest(recovery))).fetchone()
        if not saved:
            raise ValueError("That username is unavailable.")
    return recovery


def validate_password(password):
    if not 12 <= len(password) <= 256:
        raise ValueError("Use a password between 12 and 256 characters.")


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def login(username, password):
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE username=%s FOR UPDATE", (username.strip().lower(),)).fetchone()
        actual = password_hash(password, user["salt"] if user else bytes(16))
        if not user or not hmac.compare_digest(actual, user["password_hash"]):
            raise ValueError("Invalid username or password.")
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM user_sessions WHERE expires_at <= now()")
        db.execute("INSERT INTO user_sessions VALUES (%s,%s,now()+interval '8 hours')", (digest(token), user["id"]))
        return token


def identity(token):
    with connect() as db:
        return db.execute("""SELECT u.id, u.username FROM user_sessions s
            JOIN users u ON u.id=s.user_id WHERE digest=%s AND expires_at>now()""", (digest(token),)).fetchone()


def logout(token):
    with connect() as db:
        db.execute("DELETE FROM user_sessions WHERE digest=%s", (digest(token),))

def replace_password(username, proof, new_password, *, recovery=False):
    validate_password(new_password)
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE username=%s FOR UPDATE",
                          (username.strip().lower(),)).fetchone()
        if recovery:
            valid = user and user["recovery_hash"] and hmac.compare_digest(digest(proof), user["recovery_hash"])
        else:
            valid = user and hmac.compare_digest(password_hash(proof, user["salt"]), user["password_hash"])
        if user is None or not valid:
            raise ValueError("Invalid credentials.")
        salt = secrets.token_bytes(16)
        replacement = secrets.token_urlsafe(32)
        db.execute("UPDATE users SET salt=%s,password_hash=%s,recovery_hash=%s WHERE id=%s",
                   (salt,password_hash(new_password,salt),digest(replacement),user["id"]))
        db.execute("DELETE FROM user_sessions WHERE user_id=%s", (user["id"],))
        return replacement
