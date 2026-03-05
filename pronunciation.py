import re
from difflib import SequenceMatcher


_TOKEN_RE = re.compile(r"\w+")


def _tokens(text: str):
    return _TOKEN_RE.findall((text or "").lower())


def score_pronunciation(expected_text: str, spoken_text: str):
    expected = " ".join(_tokens(expected_text))
    spoken = " ".join(_tokens(spoken_text))

    if not expected:
        return {"score": 0, "missing_words": [], "extra_words": [], "message": "No expected phrase provided."}

    ratio = SequenceMatcher(None, spoken, expected).ratio()
    score = int(round(ratio * 100))

    expected_set = set(expected.split())
    spoken_set = set(spoken.split())
    missing = sorted(expected_set - spoken_set)
    extra = sorted(spoken_set - expected_set)

    if score >= 85:
        message = "Great pronunciation. Very close to target."
    elif score >= 70:
        message = "Good attempt. Practice rhythm and missing words."
    else:
        message = "Keep practicing. Listen and repeat slowly."

    return {
        "score": score,
        "missing_words": missing,
        "extra_words": extra,
        "message": message,
    }
