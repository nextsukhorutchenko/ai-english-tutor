import unittest

import vocab_engine


class TestPronunciationFeatures(unittest.TestCase):
    def test_youglish_url_is_us_and_encoded(self):
        url = vocab_engine._youglish_us_url("have a shower")
        self.assertEqual(url, "https://youglish.com/pronounce/have%20a%20shower/english/us")

    def test_intro_contains_ipa_and_youglish_link(self):
        message, _ = vocab_engine.gen_introduction(
            {
                "word": "wear",
                "phonetic": "/wer/",
                "definition": "to have clothes, shoes, or accessories on your body",
                "example": "She wears a red dress to the party.",
                "translation": "носити (одяг)",
                "mini_story": "It is cold outside.",
            }
        )

        self.assertIn("IPA (US): /wer/", message)
        self.assertIn("https://youglish.com/pronounce/wear/english/us", message)


if __name__ == "__main__":
    unittest.main()
