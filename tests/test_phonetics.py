import unittest
from unittest import mock

import phonetics


class TestPhonetics(unittest.TestCase):
    def test_extract_prefers_top_level_phonetic(self):
        payload = [{"phonetic": "wɛə", "phonetics": [{"text": "wear-2"}]}]
        self.assertEqual(phonetics._extract_phonetic(payload), "/wɛə/")

    def test_arpabet_to_ipa(self):
        self.assertEqual(phonetics._arpabet_to_ipa("AE1 P AH0 T AY0 Z ER0"), "/ˈæpətaɪzɚ/")

    def test_fetch_phonetic_phrase_falls_back_to_tokens(self):
        def fake_fetch(word, timeout_seconds=8.0):
            values = {
                "take a shower": None,
                "take": "/teɪk/",
                "shower": "/ˈʃaʊ.ɚ/",
            }
            return values.get(word)

        with mock.patch.object(phonetics, "fetch_word_phonetic", side_effect=fake_fetch):
            result = phonetics.fetch_phonetic("take a shower")

        self.assertEqual(result, "/teɪk/ /ˈʃaʊ.ɚ/")


if __name__ == "__main__":
    unittest.main()
