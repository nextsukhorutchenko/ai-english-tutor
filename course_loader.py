from assessment_agent import assess_answer
from sheets_loader import load_course


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_task(level: str, row: dict, idx: int) -> dict:
    lesson = _to_int(row.get("lesson"), 1)
    task_type = str(row.get("type", "qa")).strip().lower()
    objective_id = str(row.get("objective_id") or f"{level}.L{lesson}.{task_type}.{idx + 1}")

    return {
        "lesson": lesson,
        "type": task_type,
        "question": str(row.get("question", "")).strip(),
        "answer": str(row.get("answer", "")).strip(),
        "explanation": str(row.get("explanation", "")).strip(),
        "audio": str(row.get("audio", "")).strip(),
        "video": str(row.get("video", "")).strip(),
        "images": str(row.get("images", "")).strip(),
        "objective_id": objective_id,
    }


def get_lessons(level):
    rows = load_course(level)
    lessons = {}
    normalized_rows = [_normalize_task(level, row, i) for i, row in enumerate(rows)]

    for row in normalized_rows:
        lesson_key = str(row["lesson"])
        lessons.setdefault(lesson_key, []).append(row)

    return lessons


def get_lesson(level, lesson_id):
    lessons = get_lessons(level)
    return lessons.get(str(lesson_id), [])


def grade_task_answer(task: dict, user_answer: str, level: str = "A1"):
    expected = task.get("answer", "")
    task_type = str(task.get("type", "")).lower()

    # For match/list tasks allow comma-separated set equivalence.
    if task_type in {"match", "list"} and expected:
        exp_items = sorted(x.strip().lower() for x in str(expected).split(",") if x.strip())
        usr_items = sorted(x.strip().lower() for x in str(user_answer).split(",") if x.strip())
        if exp_items and usr_items and exp_items == usr_items:
            return assess_answer(
                question=task.get("question", ""),
                expected_answer=expected,
                student_answer=expected,
                level=level,
            )

    return assess_answer(
        question=task.get("question", ""),
        expected_answer=expected,
        student_answer=user_answer,
        level=level,
    )


def check_answer(user_answer, correct):
    task = {
        "question": "Quick answer check",
        "answer": str(correct),
    }
    result = grade_task_answer(task, user_answer, level="A1")
    return result.correct
