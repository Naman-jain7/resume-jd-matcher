from psycopg import Connection
from configs.db import DatabaseConfig
from psycopg.rows import DictRow, dict_row


def connect() -> Connection[DictRow]:
    url = DatabaseConfig().DB_DSN
    if not url:
        raise RuntimeError("Set DB_DSN and apply database/schema.sql to enable accounts.")
    db = Connection[DictRow].connect(url, row_factory=dict_row, connect_timeout=5)
    with db.transaction():
        db.execute("SET statement_timeout = '10s'")
    return db
