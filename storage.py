import os
import sqlite3
import threading
import time
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone

from config import TUTOR_DB_PATH
from logging_utils import get_logger


_LOG = get_logger(__name__)
_DB_LOCK = threading.Lock()
_DB_INITIALIZED = False
_THREAD_LOCAL = threading.local()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_thread_conn():
    target_path = os.path.abspath(TUTOR_DB_PATH)
    conn = getattr(_THREAD_LOCAL, "conn", None)
    conn_path = getattr(_THREAD_LOCAL, "conn_path", None)

    if conn is not None and conn_path == target_path:
        return conn

    if conn is not None:
        try:
            conn.close()
        except Exception:
            _LOG.exception("db_thread_conn_close_failed path=%s", conn_path)

    conn = sqlite3.connect(target_path, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    _THREAD_LOCAL.conn = conn
    _THREAD_LOCAL.conn_path = target_path
    return conn


def _should_persist_connection(path: str) -> bool:
    # Keep persistent connections for normal project DB files, but auto-close
    # temp DB paths used in tests to avoid file-lock cleanup failures on Windows.
    norm_path = os.path.abspath(path)
    temp_root = os.path.abspath(tempfile.gettempdir())
    return not norm_path.startswith(temp_root + os.sep)


def close_thread_connection() -> None:
    conn = getattr(_THREAD_LOCAL, "conn", None)
    if conn is None:
        return
    try:
        conn.close()
    except Exception:
        _LOG.exception("db_thread_conn_close_failed")
    finally:
        _THREAD_LOCAL.conn = None
        _THREAD_LOCAL.conn_path = None


@contextmanager
def get_conn():
    started = time.perf_counter()
    conn = _get_thread_conn()
    conn_path = getattr(_THREAD_LOCAL, "conn_path", "") or ""
    try:
        yield conn
    finally:
        latency_ms = int((time.perf_counter() - started) * 1000)
        _LOG.info("db_scope latency_ms=%s", latency_ms)
        if not _should_persist_connection(conn_path):
            close_thread_connection()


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

                CREATE INDEX IF NOT EXISTS idx_attempts_user_course_lesson
                ON attempts(user_id, course, lesson);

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

                CREATE INDEX IF NOT EXISTS idx_spaced_word
                ON spaced_repetition(word);

                CREATE TABLE IF NOT EXISTS word_memory (
                    user_id TEXT NOT NULL,
                    word TEXT NOT NULL,
                    translation TEXT,
                    added_at TEXT NOT NULL,
                    PRIMARY KEY(user_id, word)
                );

                CREATE INDEX IF NOT EXISTS idx_word_memory_word
                ON word_memory(word);

                CREATE TABLE IF NOT EXISTS vocab_skills (
                    user_id TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    word TEXT NOT NULL,
                    score REAL NOT NULL DEFAULT 0.0,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    correct_attempts INTEGER NOT NULL DEFAULT 0,
                    last_seen TEXT,
                    PRIMARY KEY(user_id, unit, word)
                );

                CREATE INDEX IF NOT EXISTS idx_vocab_skills_user_unit
                ON vocab_skills(user_id, unit);

                CREATE TABLE IF NOT EXISTS vocab_mistakes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    word TEXT NOT NULL,
                    unit TEXT NOT NULL DEFAULT '',
                    confused_with TEXT NOT NULL DEFAULT '',
                    mistake_type TEXT NOT NULL DEFAULT 'wrong_answer',
                    user_answer TEXT NOT NULL DEFAULT '',
                    expected_answer TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_vocab_mistakes_user
                ON vocab_mistakes(user_id, created_at);

                CREATE TABLE IF NOT EXISTS vocab_sessions (
                    user_id TEXT PRIMARY KEY,
                    unit TEXT NOT NULL,
                    word_list TEXT NOT NULL DEFAULT '[]',
                    current_word_idx INTEGER NOT NULL DEFAULT 0,
                    current_step TEXT NOT NULL DEFAULT 'intro',
                    pending_answer TEXT NOT NULL DEFAULT '',
                    extra_data TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_vocab_sessions_updated
                ON vocab_sessions(updated_at);
                """
            )
            conn.commit()
        _DB_INITIALIZED = True
