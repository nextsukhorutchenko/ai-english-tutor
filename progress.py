import json
import os
from datetime import datetime, timedelta, timezone

from storage import get_conn, init_db, utc_now_iso


init_db()
_MIGRATED = False


DEFAULT_PROGRESS = {
    "level": "A1",
    "lessons_completed": 0,
    "mistakes_made": 0,
    "words_learned": 0,
    "course": None,
    "lesson": 1,
    "question": 0,
}


def _ensure_user(user_id: str) -> None:
    uid = str(user_id)
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO user_progress(user_id, level, lessons_completed, mistakes_made, words_learned, course, lesson, question, updated_at)
            VALUES (?, 'A1', 0, 0, 0, NULL, 1, 0, ?)
            ON CONFLICT(user_id) DO NOTHING
            """,
            (uid, now),
        )
        conn.commit()


def get_all_progress():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM user_progress").fetchall()

    data = {}
    for row in rows:
        data[row["user_id"]] = {
            "level": row["level"],
            "lessons_completed": row["lessons_completed"],
            "mistakes_made": row["mistakes_made"],
            "words_learned": row["words_learned"],
            "course": row["course"],
            "lesson": row["lesson"],
            "question": row["question"],
        }
    return data


def save_all_progress(_db):
    # Compatibility shim; writes are now handled by dedicated update functions.
    return


def init_user(user_id):
    _ensure_user(str(user_id))
    return get_progress(user_id)


def get_progress(user_id):
    uid = str(user_id)
    _ensure_user(uid)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM user_progress WHERE user_id = ?", (uid,)).fetchone()

    if not row:
        return DEFAULT_PROGRESS.copy()

    return {
        "level": row["level"],
        "lessons_completed": row["lessons_completed"],
        "mistakes_made": row["mistakes_made"],
        "words_learned": row["words_learned"],
        "course": row["course"],
        "lesson": row["lesson"],
        "question": row["question"],
    }


def update_course_progress(user_id, course, lesson, question):
    uid = str(user_id)
    _ensure_user(uid)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE user_progress
            SET course = ?, lesson = ?, question = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (course, int(lesson), int(question), utc_now_iso(), uid),
        )
        conn.commit()


def add_mistake(user_id):
    uid = str(user_id)
    _ensure_user(uid)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE user_progress
            SET mistakes_made = mistakes_made + 1, updated_at = ?
            WHERE user_id = ?
            """,
            (utc_now_iso(), uid),
        )
        conn.commit()


def complete_lesson(user_id):
    uid = str(user_id)
    _ensure_user(uid)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE user_progress
            SET lessons_completed = lessons_completed + 1, updated_at = ?
            WHERE user_id = ?
            """,
            (utc_now_iso(), uid),
        )
        conn.commit()


def learn_word(user_id):
    uid = str(user_id)
    _ensure_user(uid)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE user_progress
            SET words_learned = words_learned + 1, updated_at = ?
            WHERE user_id = ?
            """,
            (utc_now_iso(), uid),
        )
        conn.commit()


def _update_mastery(user_id: str, objective_id: str, is_correct: bool):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT mastery, attempts, correct_attempts FROM mastery WHERE user_id = ? AND objective_id = ?",
            (user_id, objective_id),
        ).fetchone()

        if row:
            prev = float(row["mastery"])
            attempts = int(row["attempts"])
            correct_attempts = int(row["correct_attempts"])
        else:
            prev = 0.3
            attempts = 0
            correct_attempts = 0

        target = 1.0 if is_correct else 0.0
        lr = 0.25 if is_correct else 0.35
        new_mastery = max(0.0, min(1.0, prev + lr * (target - prev)))
        attempts += 1
        if is_correct:
            correct_attempts += 1

        conn.execute(
            """
            INSERT INTO mastery(user_id, objective_id, mastery, attempts, correct_attempts, last_seen)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, objective_id) DO UPDATE SET
                mastery = excluded.mastery,
                attempts = excluded.attempts,
                correct_attempts = excluded.correct_attempts,
                last_seen = excluded.last_seen
            """,
            (user_id, objective_id, new_mastery, attempts, correct_attempts, utc_now_iso()),
        )
        conn.commit()


def record_attempt(
    user_id,
    course,
    lesson,
    question,
    task_type,
    expected_answer,
    user_answer,
    is_correct,
    error_type="none",
    latency_ms=0,
    objective_id=None,
):
    uid = str(user_id)
    _ensure_user(uid)

    obj_id = objective_id or f"{course or 'free'}:{lesson}:{question}:{task_type or 'task'}"

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO attempts(
                user_id, created_at, course, lesson, question, task_type, objective_id,
                expected_answer, user_answer, is_correct, error_type, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                uid,
                utc_now_iso(),
                course,
                lesson,
                question,
                task_type,
                obj_id,
                expected_answer,
                user_answer,
                1 if is_correct else 0,
                error_type,
                int(latency_ms or 0),
            ),
        )
        conn.commit()

    _update_mastery(uid, obj_id, bool(is_correct))


def get_recent_mistakes(user_id, days=7) -> int:
    uid = str(user_id)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM attempts
            WHERE user_id = ? AND created_at >= ? AND is_correct = 0
            """,
            (uid, cutoff),
        ).fetchone()
    return int(row["cnt"] if row else 0)


def get_mastery_snapshot(user_id, limit=5):
    uid = str(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT objective_id, mastery, attempts
            FROM mastery
            WHERE user_id = ?
            ORDER BY mastery ASC, attempts DESC
            LIMIT ?
            """,
            (uid, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def get_mastery_average(user_id) -> float:
    uid = str(user_id)
    with get_conn() as conn:
        row = conn.execute("SELECT AVG(mastery) AS avg_mastery FROM mastery WHERE user_id = ?", (uid,)).fetchone()
    if not row or row["avg_mastery"] is None:
        return 0.0
    return float(row["avg_mastery"])


def _migrate_legacy_progress():
    global _MIGRATED
    if _MIGRATED:
        return
    path = "progress.json"
    if not os.path.exists(path):
        _MIGRATED = True
        return

    try:
        with open(path, "r", encoding="utf-8") as f:
            legacy = json.load(f)
    except Exception:
        _MIGRATED = True
        return

    for uid, payload in legacy.items():
        _ensure_user(uid)
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE user_progress
                SET level = ?, lessons_completed = ?, mistakes_made = ?, words_learned = ?,
                    course = ?, lesson = ?, question = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    payload.get("level", "A1"),
                    int(payload.get("lessons_completed", 0)),
                    int(payload.get("mistakes_made", 0)),
                    int(payload.get("words_learned", 0)),
                    payload.get("course"),
                    int(payload.get("lesson", 1)),
                    int(payload.get("question", 0)),
                    utc_now_iso(),
                    str(uid),
                ),
            )
            conn.commit()

    _MIGRATED = True


_migrate_legacy_progress()
