from agents import ask_ai_json
from schemas import ErrorAnalysisResult


def classify_misconception(
    question: str,
    expected_answer: str,
    student_answer: str,
    level: str = "A1",
) -> ErrorAnalysisResult:
    prompt = f"""
You are an error analysis tutor for English learners.

Level: {level}
Question: {question}
Expected: {expected_answer}
Student: {student_answer}

Return JSON with:
- mistake (bool)
- error_type (grammar/spelling/word_order/vocabulary/tense/article/preposition/pronunciation/meaning/other)
- explanation (short, A1-friendly)
- correct_sentence
- tips (list of 1-3 short tips)
"""
    try:
        return ask_ai_json(
            prompt,
            ErrorAnalysisResult,
            task_type="error_analysis",
            prefer_cloud=True,
        )
    except ValueError:
        return ErrorAnalysisResult(
            mistake=True,
            error_type="other",
            explanation="The answer does not match expected meaning.",
            correct_sentence=expected_answer,
            tips=["Compare your answer with the expected sentence."],
        )
