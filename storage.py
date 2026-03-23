
import os
import psycopg2
from psycopg2.extras import Json
from typing import Any, Dict, Iterable, Tuple
from logger_setup import get_logger
from config import DATABASE_URL

logger = get_logger("storage")

class Postgres:
    def __init__(self, dsn: str = DATABASE_URL):
        if not dsn:
            raise RuntimeError("DATABASE_URL is required")
        self._dsn = dsn
        self._conn = None

    def connect(self):
        if self._conn is None or self._conn.closed:
            self._conn = psycopg2.connect(self._dsn)
            self._conn.autocommit = True
        return self._conn

    def init_schema(self):
        """
        Ensures the 'posts' table exists. Adds a unique index on Reddit/4chan IDs.
        If TimescaleDB isn't available, skips hypertable creation.
        """
        conn = self.connect()
        with conn.cursor() as cur:
            # 1️⃣ Create table (no UNIQUE constraint here)
            cur.execute("""
            CREATE TABLE IF NOT EXISTS posts(
            board_name TEXT NOT NULL,
            thread_number BIGINT NOT NULL,
            post_number BIGINT NOT NULL,
            created_at TIMESTAMP NOT NULL,
            data JSONB NOT NULL
            );
            """)

            # 2️⃣ Create unique index that enforces uniqueness by board_name + JSON id
            cur.execute("""
            DO $$
            BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_indexes
                WHERE indexname = 'posts_unique_id_idx'
            ) THEN
                CREATE UNIQUE INDEX posts_unique_id_idx
                ON posts (board_name, (data->>'id'));
            END IF;
            END$$;
            """)

            # # 3️⃣ Try Timescale hypertable conversion (safe to ignore if not available)
            # try:
            #     cur.execute("SELECT create_hypertable('posts','created_at');")
            #     logger.info("Timescale hypertable created (or already exists).")
            # except Exception as e:
            #     logger.info("Timescale create_hypertable skipped: %s", e)

    def insert_posts(self, rows: Iterable[Tuple[str, int, int, str, Dict[str, Any]]]) -> int:
        """
        rows: iterable of (board, thread_no, post_no, created_at_iso, data_dict)
        Returns number of rows inserted (conflict ignored).
        """
        conn = self.connect()
        inserted = 0
        with conn.cursor() as cur:
            for board, thread_no, post_no, created_at_iso, data in rows:
                cur.execute(
                    """
                    INSERT INTO posts (board_name, thread_number, post_number, created_at, data)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (board_name, (data->>'id')) DO NOTHING;
                    """,
                    (board, thread_no, post_no, created_at_iso, Json(data)),
                )
                inserted += cur.rowcount  # 1 if inserted, 0 if conflict
        return inserted
