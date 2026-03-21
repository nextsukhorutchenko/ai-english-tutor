import concurrent.futures
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agents
import repetition
import sheets_loader
import storage
from handlers.course import _resolve_media_path
from handlers.utils import md_escape


class TestSrsIdempotency(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "srs_test.db")
        self.old_db_path = storage.TUTOR_DB_PATH
        self.old_db_initialized = storage._DB_INITIALIZED
        storage.TUTOR_DB_PATH = self.db_path
        storage._DB_INITIALIZED = False
        storage.init_db()

    def tearDown(self):
        storage.TUTOR_DB_PATH = self.old_db_path
        storage._DB_INITIALIZED = self.old_db_initialized
        self.tmp.cleanup()

    def test_schedule_does_not_overwrite_existing_card(self):
        with storage.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO spaced_repetition(
                    user_id, word, easiness, interval_days, repetitions, due_date, last_quality, updated_at
                ) VALUES (?, ?, 2.5, 14, 4, ?, 5, ?)
                """,
                ("u1", "apple", "2099-01-01", "2099-01-01T00:00:00+00:00"),
            )
            conn.commit()

        repetition.schedule("u1", "apple")

        with storage.get_conn() as conn:
            row = conn.execute(
                "SELECT due_date, interval_days, repetitions FROM spaced_repetition WHERE user_id=? AND word=?",
                ("u1", "apple"),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["due_date"], "2099-01-01")
        self.assertEqual(int(row["interval_days"]), 14)
        self.assertEqual(int(row["repetitions"]), 4)


class TestMediaPathGuard(unittest.TestCase):
    def test_media_path_allows_only_local_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            media_file = base / "clip.mp3"
            media_file.write_bytes(b"audio")

            safe = _resolve_media_path(str(base), "clip.mp3")
            self.assertEqual(safe, media_file.resolve())

            self.assertIsNone(_resolve_media_path(str(base), "../secrets.txt"))
            self.assertIsNone(_resolve_media_path(str(base), str(media_file.resolve())))


class TestMarkdownEscaping(unittest.TestCase):
    def test_md_escape_escapes_markdown_chars(self):
        text = "*hello* [world]_x_"
        escaped = md_escape(text)
        self.assertIn(r"\*hello\*", escaped)
        self.assertIn(r"\[world\]", escaped)
        self.assertIn(r"\_x\_", escaped)


class TestOllamaTimeoutRetry(unittest.TestCase):
    class _TimeoutFuture:
        def result(self, timeout=None):
            raise concurrent.futures.TimeoutError()

    class _TimeoutPool:
        def __init__(self):
            self.calls = 0

        def submit(self, *args, **kwargs):
            self.calls += 1
            return TestOllamaTimeoutRetry._TimeoutFuture()

    def test_ask_ai_retries_and_returns_timeout_error(self):
        pool = self._TimeoutPool()
        with mock.patch.object(agents, "_OLLAMA_POOL", pool), mock.patch.object(
            agents, "OLLAMA_MAX_RETRIES", 1
        ), mock.patch.object(agents, "OLLAMA_RETRY_BACKOFF_SECONDS", 0.0), mock.patch.object(
            agents, "OLLAMA_TIMEOUT_SECONDS", 0.01
        ):
            result = agents.ask_ai("ping")

        self.assertIn("timed out", result.lower())
        self.assertEqual(pool.calls, 2)


class TestSheetsRowValidation(unittest.TestCase):
    def test_sanitize_rows_filters_invalid_rows(self):
        rows = [
            {"lesson": "1", "type": "qa", "question": "What is this?", "answer": "A pen"},
            {"lesson": "x", "type": "qa", "question": "Bad lesson"},
            {"lesson": "2", "type": "", "question": "Bad type"},
            {"lesson": "3", "type": "qa", "question": ""},
        ]
        sanitized = sheets_loader._sanitize_rows("A1", rows, "test")
        self.assertEqual(len(sanitized), 1)
        self.assertEqual(sanitized[0]["lesson"], "1")
        self.assertEqual(sanitized[0]["type"], "qa")
        self.assertEqual(sanitized[0]["question"], "What is this?")


if __name__ == "__main__":
    unittest.main()
