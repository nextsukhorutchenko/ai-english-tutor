import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from config import TUTOR_DB_PATH


_DB_LOCK = threading.Lock()
_DB_INITIALIZED = False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_conn():
    conn = sqlite3.connect(TUTOR_DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    global _DB_INITIALIZED
    if _DB_INITIALIZED:
        return

    with _DB_LOCK:
        if _DB_INITIALIZED:
            return
        with get_conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS user_progress (
                    user_id TEXT PRIMARY KEY,
                    level TEXT NOT NULL DEFAULT 'A1',
                    lessons_completed INTEGER NOT NULL DEFAULT 0,
                    mistakes_made INTEGER NOT NULL DEFAULT 0,
                    words_learned INTEGER NOT NULL DEFAULT 0,
                    course TEXT,
                    lesson INTEGER NOT NULL DEFAULT 1,
                    question INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    course TEXT,
                    lesson INTEGER,
                    question INTEGER,
                    task_type TEXT,
                    objective_id TEXT,
                    expected_answer TEXT,
                    user_answer TEXT,
                    is_correct INTEGER NOT NULL DEFAULT 0,
                    error_type TEXT,
                    latency_ms INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_attempts_user_created
                ON attempts(user_id, created_at);

                CREATE TABLE IF NOT EXISTS mastery (
                    user_id TEXT NOT NULL,
                    objective_id TEXT NOT NULL,
                    mastery REAL NOT NULL DEFAULT 0.3,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    correct_attempts INTEGER NOT NULL DEFAULT 0,
                    last_seen TEXT NOT NULL,
                    PRIMARY KEY(user_id, objective_id)
                );

                CREATE TABLE IF NOT EXISTS spaced_repetition (
                    user_id TEXT NOT NULL,
                    word TEXT NOT NULL,
                    easiness REAL NOT NULL DEFAULT 2.5,
                    interval_days INTEGER NOT NULL DEFAULT 0,
                    repetitions INTEGER NOT NULL DEFAULT 0,
                    due_date TEXT NOT NULL,
                    last_quality INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(user_id, word)
                );

                CREATE INDEX IF NOT EXISTS idx_spaced_due
                ON spaced_repetition(user_id, due_date);

                CREATE TABLE IF NOT EXISTS word_memory (
                    user_id TEXT NOT NULL,
                    word TEXT NOT NULL,
                    translation TEXT,
                    added_at TEXT NOT NULL,
                    PRIMARY KEY(user_id, word)
                );
                """
            )
            conn.commit()
        _DB_INITIALIZED = True
