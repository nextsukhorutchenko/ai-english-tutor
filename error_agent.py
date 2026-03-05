from misconception_agent import classify_misconception


def analyze_error(sentence: str, level: str = "A1") -> str:
    result = classify_misconception(
        question="Free-form grammar check",
        expected_answer="",
        student_answer=sentence,
        level=level,
    )

    if not result.mistake:
        return "No mistakes found."

    tips = "\n".join(f"- {tip}" for tip in result.tips[:3]) if result.tips else "- Keep practicing."
    return (
        f"Mistake type: {result.error_type}\n"
        f"Explanation: {result.explanation}\n"
        f"Correct sentence: {result.correct_sentence}\n"
        f"Tips:\n{tips}"
    )
