import re
from difflib import SequenceMatcher

from agents import ask_ai_json
from schemas import AssessmentResult


_PUNCT_RE = re.compile(r"[^\w\s]")


def _normalize(text: str) -> str:
    cleaned = _PUNCT_RE.sub(" ", (text or "").lower())
    cleaned = " ".join(cleaned.split())
    return cleaned


def _quick_match(user_answer: str, expected_answer: str) -> AssessmentResult | None:
    u = _normalize(user_answer)
    e = _normalize(expected_answer)
    if not e:
        return AssessmentResult(
            correct=True,
            score=100,
            feedback="Accepted.",
            accepted_answer=user_answer,
            correction="",
            error_type="none",
        )

    if u == e:
        return AssessmentResult(
            correct=True,
            score=100,
            feedback="Correct.",
            accepted_answer=expected_answer,
            correction="",
            error_type="none",
        )

    ratio = SequenceMatcher(None, u, e).ratio()
    if ratio >= 0.92:
        return AssessmentResult(
            correct=True,
            score=90,
            feedback="Almost perfect. Small typo only.",
            accepted_answer=expected_answer,
            correction=expected_answer,
            error_type="typo",
        )
    return None


def assess_answer(
    question: str,
    expected_answer: str,
    student_answer: str,
    level: str = "A1",
) -> AssessmentResult:
    quick = _quick_match(student_answer, expected_answer)
    if quick:
        return quick

    prompt = f"""
You grade student answers for an English tutor.
Use strict but fair rubric.

Level: {level}
Question: {question}
Expected answer: {expected_answer}
Student answer: {student_answer}

Rules:
- Accept minor punctuation and article differences if meaning is unchanged.
- If wrong, provide brief, supportive feedback.
- error_type can be one of: grammar, spelling, word_order, vocabulary, tense, article, preposition, pronunciation, meaning, other.

Return JSON with fields:
correct (bool), score (0-100), feedback, accepted_answer, correction, error_type.
"""
    try:
        result = ask_ai_json(
            prompt,
            AssessmentResult,
            task_type="ambiguous_grading",
            prefer_cloud=True,
        )
    except ValueError:
        result = AssessmentResult(
            correct=False,
            score=20,
            feedback="Not correct yet. Try again.",
            accepted_answer=expected_answer,
            correction=expected_answer,
            error_type="other",
        )

    if result.accepted_answer == "":
        result.accepted_answer = expected_answer
    if not result.correction and not result.correct:
        result.correction = expected_answer
    return result
