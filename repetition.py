import datetime
import json
import os

from storage import get_conn, init_db, utc_now_iso


init_db()
_MIGRATED = False


def _today():
    return datetime.date.today()


def _sm2(easiness: float, interval: int, repetitions: int, quality: int):
    quality = max(0, min(5, int(quality)))
    new_e = easiness + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    new_e = max(1.3, new_e)

    if quality < 3:
        return new_e, 1, 0
    if repetitions == 0:
        return new_e, 1, 1
    if repetitions == 1:
        return new_e, 3, 2
    return new_e, int(round(interval * new_e)), repetitions + 1


def schedule(user_id, word):
    uid = str(user_id)
    today = _today()
    due = today + datetime.timedelta(days=1)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO spaced_repetition(user_id, word, easiness, interval_days, repetitions, due_date, last_quality, updated_at)
            VALUES (?, ?, 2.5, 0, 0, ?, 0, ?)
            ON CONFLICT(user_id, word) DO UPDATE SET
                due_date = excluded.due_date,
                updated_at = excluded.updated_at
            """,
            (uid, word.strip().lower(), due.isoformat(), utc_now_iso()),
        )
        conn.commit()


def grade_review(user_id, word, quality):
    uid = str(user_id)
    key = word.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT easiness, interval_days, repetitions
            FROM spaced_repetition
            WHERE user_id = ? AND word = ?
            """,
            (uid, key),
        ).fetchone()

        if not row:
            schedule(uid, key)
            row = conn.execute(
                "SELECT easiness, interval_days, repetitions FROM spaced_repetition WHERE user_id = ? AND word = ?",
                (uid, key),
            ).fetchone()

        easiness = float(row["easiness"])
        interval = int(row["interval_days"])
        repetitions = int(row["repetitions"])

        new_e, new_interval, new_reps = _sm2(easiness, interval, repetitions, int(quality))
        due = _today() + datetime.timedelta(days=new_interval)

        conn.execute(
            """
            UPDATE spaced_repetition
            SET easiness = ?, interval_days = ?, repetitions = ?, due_date = ?, last_quality = ?, updated_at = ?
            WHERE user_id = ? AND word = ?
            """,
            (
                new_e,
                new_interval,
                new_reps,
                due.isoformat(),
                int(max(0, min(5, quality))),
                utc_now_iso(),
                uid,
                key,
            ),
        )
        conn.commit()


def get_due_words(user_id):
    uid = str(user_id)
    today = _today().isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT word
            FROM spaced_repetition
            WHERE user_id = ? AND due_date <= ?
            ORDER BY due_date ASC, word ASC
            """,
            (uid, today),
        ).fetchall()
    return [r["word"] for r in rows]


def get_due_cards(user_id, limit=20):
    uid = str(user_id)
    today = _today().isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT word, due_date, interval_days, repetitions, easiness
            FROM spaced_repetition
            WHERE user_id = ? AND due_date <= ?
            ORDER BY due_date ASC, word ASC
            LIMIT ?
            """,
            (uid, today, int(limit)),
        ).fetchall()
    return [dict(r) for r in rows]


def _migrate_legacy_users():
    global _MIGRATED
    if _MIGRATED:
        return
    path = "users.json"
    if not os.path.exists(path):
        _MIGRATED = True
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        _MIGRATED = True
        return

    with get_conn() as conn:
        for item in data:
            uid = str(item.get("user_id", ""))
            word = str(item.get("word", "")).strip().lower()
            due = str(item.get("review", _today().isoformat()))
            if not uid or not word:
                continue
            conn.execute(
                """
                INSERT INTO spaced_repetition(user_id, word, easiness, interval_days, repetitions, due_date, last_quality, updated_at)
                VALUES (?, ?, 2.5, 0, 0, ?, 0, ?)
                ON CONFLICT(user_id, word) DO UPDATE SET
                    due_date = excluded.due_date,
                    updated_at = excluded.updated_at
                """,
                (uid, word, due, utc_now_iso()),
            )
        conn.commit()

    _MIGRATED = True


_migrate_legacy_users()
