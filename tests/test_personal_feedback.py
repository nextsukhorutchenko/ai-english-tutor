import unittest

import vocab_engine


class TestPersonalFeedbackCleanup(unittest.TestCase):
    def test_replaces_contradictory_instead_of_feedback(self):
        raw = (
            'Great answer! Just a small correction: it\'s "have a shower" '
            'instead of "have a shower." Keep up the good habits!'
        )
        cleaned = vocab_engine._clean_personal_feedback(raw, "have a shower every day")

        self.assertIn("add a subject", cleaned.lower())
        self.assertIn("I have a shower every day.", cleaned)

    def test_keeps_valid_feedback(self):
        raw = 'Great answer! Small correction: say "I have a shower every day."'
        cleaned = vocab_engine._clean_personal_feedback(raw, "have a shower every day")
        self.assertEqual(cleaned, raw)

    def test_empty_feedback_uses_safe_fallback(self):
        cleaned = vocab_engine._clean_personal_feedback("", "sometimes in the morning")
        self.assertEqual(cleaned, "Great answer. Keep going.")


if __name__ == "__main__":
    unittest.main()
