import json
import os
import tempfile
import unittest
from unittest import mock

import storage
import vocab_engine


class TestVocabAnswerChecks(unittest.TestCase):
    def test_answer_allows_sentence_for_bracketed_expected(self):
        ok = vocab_engine._check_answer("He is my brother.", "[Me’s brother]", "gap_fill")
        self.assertTrue(ok)

    def test_answer_allows_expected_with_no_change_note(self):
        ok = vocab_engine._check_answer(
            "I have a shower every morning.",
            "I have a shower every morning. (No change needed)",
            "error_detect",
        )
        self.assertTrue(ok)

    def test_error_detection_sanitizes_no_change_note(self):
        with mock.patch.object(
            vocab_engine,
            "ask_ai",
            return_value=(
                "WRONG: I have a shower every morning.\n"
                "CORRECT: I have a shower every morning. (No change needed)"
            ),
        ):
            _, expected = vocab_engine.gen_error_detection(
                {"word": "have a shower", "definition": "wash your body"},
                [],
            )

        self.assertEqual(expected, "I have a shower every morning.")

    def test_error_detection_forces_wrong_sentence_if_ai_returns_same(self):
        with mock.patch.object(
            vocab_engine,
            "ask_ai",
            return_value=(
                "WRONG: His trousers are too small.\n"
                "CORRECT: His trousers are too small."
            ),
        ):
            msg, expected = vocab_engine.gen_error_detection(
                {"word": "trousers", "definition": "pants"},
                [],
            )

        self.assertEqual(expected, "His trousers are too small.")
        self.assertIn("His trousers is too small.", msg)
        self.assertIn("Write the corrected sentence:", msg)


    def test_extract_sentences_accepts_numbered_lines(self):
        text = "1) I wear blue trousers.\n2) My trousers are clean.\n3) These trousers are comfortable."
        sentences = vocab_engine._extract_sentences(text)
        self.assertEqual(len(sentences), 3)
        self.assertEqual(sentences[0], "I wear blue trousers.")

    def test_sentence_practice_get_married_applies_tense_rules(self):
        sentences = [
            "I get married.",
            "I get married in 2017.",
            "My parents get married in 1988.",
        ]
        with mock.patch.object(
            vocab_engine,
            "ask_ai",
            return_value="1) We got married in June.\n2) She is getting married next year.\n3) They are married now.",
        ):
            feedback = vocab_engine._evaluate_sentence_practice(
                sentences,
                "get married",
                {"definition": "to become someone's husband or wife"},
            )

        self.assertIn("Structure:", feedback)
        self.assertIn("Grammar:", feedback)
        self.assertIn("Spelling:", feedback)
        self.assertIn("Correction:", feedback)
        self.assertIn("I got married in 2017.", feedback)
        self.assertIn("My parents got married in 1988.", feedback)
        self.assertIn("Головне правило", feedback)

    def test_sentence_practice_get_married_handles_spelling_and_structure(self):
        with mock.patch.object(
            vocab_engine,
            "ask_ai",
            return_value="1) We got married in June.\n2) She is getting married next year.\n3) They are married now.",
        ):
            feedback = vocab_engine._evaluate_sentence_practice(
                ["She got Married to Vitya 2009."],
                "get married",
                {"definition": "to become someone's husband or wife"},
            )

        self.assertIn("Missing preposition before year", feedback)
        self.assertIn("Capitalization error", feedback)
        self.assertIn("She got married to Vitya in 2009.", feedback)


    def test_sentence_practice_fallback_enforces_required_sections(self):
        with mock.patch.object(vocab_engine, "ask_ai", return_value="nonsense"):
            feedback = vocab_engine._evaluate_sentence_practice(
                ["I play football.", "She play football.", "We plays football."],
                "play",
                {"definition": "to do sport"},
            )

        self.assertGreaterEqual(feedback.count("Structure:"), 3)
        self.assertGreaterEqual(feedback.count("Grammar:"), 3)
        self.assertGreaterEqual(feedback.count("Spelling:"), 3)
        self.assertGreaterEqual(feedback.count("Correction:"), 3)
class TestVocabContinueInput(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "vocab_fix.db")
        self.old_db_path = storage.TUTOR_DB_PATH
        self.old_db_initialized = storage._DB_INITIALIZED
        storage.TUTOR_DB_PATH = self.db_path
        storage._DB_INITIALIZED = False
        storage.init_db()

    def tearDown(self):
        storage.TUTOR_DB_PATH = self.old_db_path
        storage._DB_INITIALIZED = self.old_db_initialized
        self.tmp.cleanup()

    def test_ok_advances_answer_step(self):
        with storage.get_conn() as conn:
            conn.execute(
                """
                INSERT INTO vocab_sessions(user_id, unit, word_list, current_word_idx, current_step, pending_answer, extra_data, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "u1",
                    "family",
                    json.dumps(["brother"]),
                    0,
                    "memory_recall",
                    "a boy or man who has the same parents as you",
                    "{}",
                    storage.utc_now_iso(),
                ),
            )
            conn.commit()

        result = vocab_engine.submit_answer("u1", "ok")
        self.assertEqual(result.get("step"), "complete")

    def test_old_visual_step_migrates_to_sentence_practice(self):
        with storage.get_conn() as conn:
            conn.execute("DELETE FROM vocab_sessions WHERE user_id = ?", ("u2",))
            conn.execute(
                """
                INSERT INTO vocab_sessions(user_id, unit, word_list, current_word_idx, current_step, pending_answer, extra_data, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "u2",
                    "family",
                    json.dumps(["brother"]),
                    0,
                    "visual",
                    "",
                    "{}",
                    storage.utc_now_iso(),
                ),
            )
            conn.commit()

        result = vocab_engine.get_current_step("u2")

        self.assertEqual(result.get("step"), "sentence_practice")


if __name__ == "__main__":
    unittest.main()








