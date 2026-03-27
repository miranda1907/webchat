"""
Startup migration — adds new columns to existing tables if they are missing.
Safe to run on every startup. Supports PostgreSQL only (SQLite is ignored
since this project is configured for PostgreSQL via docker-compose).
"""
from sqlalchemy import text, inspect
from database import engine, DATABASE_URL


def _column_exists(conn, table: str, column: str) -> bool:
    """Check whether a column exists in the given table."""
    inspector = inspect(conn)
    cols = [c["name"] for c in inspector.get_columns(table)]
    return column in cols


# Each migration: (table, column, sql_type_and_default)
COLUMN_MIGRATIONS = [
    ("users", "display_name",       "VARCHAR(100) DEFAULT ''"),
    ("users", "bio",                "VARCHAR(300) DEFAULT ''"),
    ("users", "avatar_stored_name", "VARCHAR DEFAULT NULL"),
    ("users", "manual_status",      "VARCHAR(16) DEFAULT NULL"),
    ("users", "status_message",     "VARCHAR(150) DEFAULT ''"),
]

# Extra index migrations (CREATE INDEX IF NOT EXISTS is idempotent)
INDEX_MIGRATIONS = [
    "CREATE INDEX IF NOT EXISTS ix_messages_room_id_id ON messages (room_id, id)",
    "CREATE INDEX IF NOT EXISTS ix_messages_pc_id_id ON messages (personal_chat_id, id)",
]


def run_migrations():
    if DATABASE_URL.startswith("sqlite"):
        print("Migrations: SQLite detected, skipping ALTER TABLE migrations.")
        return

    added = 0
    with engine.connect() as conn:
        for table, column, typedef in COLUMN_MIGRATIONS:
            if not _column_exists(conn, table, column):
                conn.execute(text(
                    f"ALTER TABLE {table} ADD COLUMN {column} {typedef}"
                ))
                conn.commit()
                print(f"Migration: added column {table}.{column}")
                added += 1
    if added == 0:
        print("Migrations: all columns already present, nothing to do.")
    else:
        print(f"Migrations: {added} column(s) added.")

    # Create indexes if missing
    with engine.connect() as conn:
        for sql in INDEX_MIGRATIONS:
            try:
                conn.execute(text(sql))
                conn.commit()
            except Exception:
                pass
