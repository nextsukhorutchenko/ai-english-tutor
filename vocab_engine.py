"""
AI Vocabulary Engine — activity types, skill graph, mistake classifier,
adaptive difficulty, and session manager for the English Tutor bot.
"""

import json
import random
import re
from typing import Optional
from urllib.parse import quote

from agents import ask_ai
from storage import get_conn, utc_now_iso
from vocab_data import get_unit, get_unit_names, get_word_data

# ── Activity step names (learning loop order) ────────────────────────────
STEPS = ["intro", "sentence_practice", "gap_fill", "personal", "done"]
_CONTINUE_INPUTS = {"ok", "okay", "continue", "next"}
_FILLER_WORDS = {
    "a",
    "an",
    "the",
    "is",
    "am",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "my",
    "your",
    "his",
    "her",
    "our",
    "their",
    "me",
    "i",
    "he",
    "she",
    "it",
    "we",
    "they",
}
_PERSONAL_PRONOUNS = {"i", "you", "he", "she", "it", "we", "they"}
_COMMON_VERB_STARTERS = {
    "am",
    "are",
    "is",
    "have",
    "has",
    "had",
    "do",
    "does",
    "did",
    "go",
    "goes",
    "went",
    "like",
    "likes",
    "work",
    "works",
    "study",
    "studies",
    "live",
    "lives",
    "eat",
    "eats",
    "drink",
    "drinks",
    "play",
    "plays",
}


# ═══════════════════════════════════════════════════════════════════════════
#  1. ACTIVITY GENERATORS — each returns (message_text, expected_answer | None)
# ═══════════════════════════════════════════════════════════════════════════

def _youglish_us_url(term: str) -> str:
    encoded = quote(str(term or "").strip())
    if not encoded:
        return "https://youglish.com"
    return f"https://youglish.com/pronounce/{encoded}/english/us"


def _inject_simple_grammar_error(sentence: str) -> str:
    text = str(sentence or "").strip()
    if not text:
        return ""

    substitutions = [
        (r"\bare\b", "is"),
        (r"\bis\b", "are"),
        (r"\bhave\b", "has"),
        (r"\bhas\b", "have"),
        (r"\ba\b", "an"),
        (r"\ban\b", "a"),
        (r"\bmy\b", "me"),
        (r"\bhis\b", "him"),
        (r"\bher\b", "she"),
    ]
    for pattern, replacement in substitutions:
        mutated = re.sub(pattern, replacement, text, count=1, flags=re.IGNORECASE)
        if _normalize_text(mutated) != _normalize_text(text):
            return mutated

    if "'s" in text:
        mutated = text.replace("'s", "s", 1)
        if _normalize_text(mutated) != _normalize_text(text):
            return mutated

    return ""


def gen_introduction(word_data: dict) -> tuple[str, None]:
    """Step 1 — Word Introduction: show word + meaning + example + UA + mini-story."""
    w = word_data
    phonetic = str(w.get("phonetic", "")).strip()
    phonetic_line = f"🔤 IPA (US): {phonetic}\n\n" if phonetic else ""
    youglish_url = _youglish_us_url(w.get("word", ""))

    msg = (
        f"📚 *Word of the lesson*\n\n"
        f"*{w['word'].upper()}*\n\n"
        f"{phonetic_line}"
        f"📖 Meaning:\n{w['definition']}\n\n"
        f"💬 Example:\n_{w['example']}_\n\n"
        f"🇺🇦 UA:\n{w['translation']}\n\n"
        f"📝 Mini-story:\n{w.get('mini_story', '')}\n\n"
        f"🎧 YouGlish (US): {youglish_url}\n\n"
        f"Type *ok* to continue ➡️"
    )
    return msg, None  # no answer expected — user types "ok"


def gen_sentence_practice(word_data: dict) -> tuple[str, None]:
    """Step 2 — Sentence Practice: student writes 3 own sentences with target word."""
    w = word_data
    msg = (
        f"✍️ *Sentence Practice*\n\n"
        f"Write *3 short sentences* using *{w['word']}*.\n"
        f"Use one sentence per line.\n\n"
        f"Example format:\n"
        f"1) ...\n"
        f"2) ...\n"
        f"3) ..."
    )
    return msg, None


def gen_error_detection(word_data: dict, unit_words: list[dict]) -> tuple[str, str]:
    """Step 2 — Error Detection: find the mistake in the sentence."""
    w = word_data

    prompt = (
        f"You are an English teacher. Create a sentence using the word '{w['word']}' "
        f"(meaning: {w['definition']}) that contains ONE obvious grammatical mistake.\n"
        f"The mistake should be related to possessives, articles, or word forms.\n\n"
        f"Format EXACTLY:\n"
        f"WRONG: [sentence with mistake]\n"
        f"CORRECT: [corrected sentence]\n\n"
        f"Keep the sentence short (under 10 words)."
    )
    raw = ask_ai(prompt, task_type="deterministic", prefer_cloud=False)

    wrong = ""
    correct = ""
    for line in raw.strip().split("\n"):
        line_s = line.strip()
        if line_s.upper().startswith("WRONG:"):
            wrong = line_s.split(":", 1)[1].strip()
        elif line_s.upper().startswith("CORRECT:"):
            correct = line_s.split(":", 1)[1].strip()
    if re.search(r"\b(no\s+change\s+needed|unchanged|already\s+correct)\b", correct, flags=re.IGNORECASE):
        cleaned_correct = re.sub(
            r"\(\s*(no\s+change\s+needed|unchanged|already\s+correct)[^)]*\)",
            "",
            correct,
            flags=re.IGNORECASE,
        ).strip()
        correct = cleaned_correct or wrong

    if correct and _normalize_text(wrong) == _normalize_text(correct):
        wrong = _inject_simple_grammar_error(correct) or wrong

    if not wrong or not correct:
        # Fallback
        wrong = f"{w['word'].title()} brother is tall."
        correct = f"{w['word'].title()}'s brother is tall."

    msg = (
        f"🔍 *Error Detection*\n\n"
        f"Find and correct the mistake:\n\n"
        f"❌ _{wrong}_\n\n"
        f"Write the corrected sentence:"
    )
    return msg, correct


def gen_gap_fill(word_data: dict, unit_words: list[dict]) -> tuple[str, str]:
    """Step 3 — Gap Fill: fill the blank."""
    w = word_data
    word_lower = w["word"].lower()

    prompt = (
        f"You are an English teacher. Create a simple fill-the-gap exercise "
        f"where the answer is '{w['word']}'.\n"
        f"The sentence should clearly point to the word's meaning: {w['definition']}\n\n"
        f"Format EXACTLY:\n"
        f"SENTENCE: [sentence with ______ replacing the word]\n"
        f"ANSWER: {w['word']}\n\n"
        f"Keep the sentence short and clear."
    )
    raw = ask_ai(prompt, task_type="deterministic", prefer_cloud=False)

    sentence = ""
    for line in raw.strip().split("\n"):
        line_s = line.strip()
        if line_s.upper().startswith("SENTENCE:"):
            sentence = line_s.split(":", 1)[1].strip()
            break

    if not sentence:
        # Fallback: use the example with word blanked out
        import re
        sentence = re.sub(
            re.escape(w["word"]),
            "______",
            w["example"],
            flags=re.IGNORECASE,
            count=1,
        )

    msg = (
        f"✏️ *Gap Fill*\n\n"
        f"Fill the gap:\n\n"
        f"_{sentence}_\n\n"
        f"Write the missing word:"
    )
    return msg, word_lower


def gen_personal_question(word_data: dict) -> tuple[str, None]:
    """Step 4 — Personalization: ask about the user's real life."""
    w = word_data

    prompt = (
        f"You are an English teacher. The student just learned '{w['word']}' "
        f"(meaning: {w['definition']}).\n"
        f"Ask ONE short personal question to the student about their real life "
        f"related to '{w['word']}'.\n"
        f"Just write the question, nothing else. Keep it simple and friendly."
    )
    question = ask_ai(prompt, task_type="short_explanation", prefer_cloud=False).strip()

    msg = (
        f"💬 *Now about you!*\n\n"
        f"{question}\n\n"
        f"_(Write your answer in English — I'll check it!)_"
    )
    return msg, None  # AI will evaluate freely


def gen_memory_recall(user_id: str, unit: str) -> tuple[str, str] | None:
    """Optional — Memory Recall: quiz previously learned words."""
    uid = str(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT word, score FROM vocab_skills
            WHERE user_id = ? AND unit = ? AND attempts > 0
            ORDER BY score ASC
            LIMIT 5
            """,
            (uid, unit),
        ).fetchall()

    if not rows:
        return None

    words = [dict(r) for r in rows]
    # Pick the weakest word
    target = words[0]
    word_info = get_word_data(unit, target["word"])
    if not word_info:
        return None

    other_words = [w["word"] for w in words[1:4]]
    word_list = ", ".join([target["word"]] + other_words) if other_words else target["word"]

    msg = (
        f"🧠 *Memory Recall*\n\n"
        f"You have studied these words:\n"
        f"*{word_list}*\n\n"
        f"What does *\"{target['word']}\"* mean?\n\n"
        f"_(Write the definition or translation)_"
    )
    return msg, word_info["definition"]


# ═══════════════════════════════════════════════════════════════════════════
#  2. SKILL GRAPH
# ═══════════════════════════════════════════════════════════════════════════

def get_skill_graph(user_id: str, unit: str) -> dict[str, float]:
    """Return {word: score} for all words the user has attempted in this unit."""
    uid = str(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT word, score FROM vocab_skills WHERE user_id = ? AND unit = ?",
            (uid, unit),
        ).fetchall()
    return {r["word"]: float(r["score"]) for r in rows}


def update_skill(user_id: str, unit: str, word: str, is_correct: bool) -> float:
    """Update skill score for a word using exponential moving average. Returns new score."""
    uid = str(user_id)
    word_lower = word.strip().lower()
    now = utc_now_iso()

    with get_conn() as conn:
        row = conn.execute(
            "SELECT score, attempts, correct_attempts FROM vocab_skills WHERE user_id = ? AND unit = ? AND word = ?",
            (uid, unit, word_lower),
        ).fetchone()

        if row:
            prev = float(row["score"])
            attempts = int(row["attempts"])
            correct_attempts = int(row["correct_attempts"])
        else:
            prev = 0.0
            attempts = 0
            correct_attempts = 0

        target = 1.0 if is_correct else 0.0
        lr = 0.3 if is_correct else 0.4
        new_score = max(0.0, min(1.0, prev + lr * (target - prev)))
        attempts += 1
        if is_correct:
            correct_attempts += 1

        conn.execute(
            """
            INSERT INTO vocab_skills(user_id, unit, word, score, attempts, correct_attempts, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, unit, word) DO UPDATE SET
                score = excluded.score,
                attempts = excluded.attempts,
                correct_attempts = excluded.correct_attempts,
                last_seen = excluded.last_seen
            """,
            (uid, unit, word_lower, new_score, attempts, correct_attempts, now),
        )
        conn.commit()

    return new_score


def get_weak_words(user_id: str, unit: str, n: int = 5) -> list[dict]:
    """Return the n weakest words for this user/unit."""
    uid = str(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT word, score, attempts FROM vocab_skills
            WHERE user_id = ? AND unit = ?
            ORDER BY score ASC, attempts DESC
            LIMIT ?
            """,
            (uid, unit, n),
        ).fetchall()
    return [dict(r) for r in rows]


# ═══════════════════════════════════════════════════════════════════════════
#  3. MISTAKE CLASSIFIER
# ═══════════════════════════════════════════════════════════════════════════

def record_vocab_mistake(
    user_id: str,
    word: str,
    unit: str,
    user_answer: str,
    expected_answer: str,
    confused_with: str = "",
    mistake_type: str = "wrong_answer",
):
    uid = str(user_id)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO vocab_mistakes(user_id, word, unit, confused_with, mistake_type, user_answer, expected_answer, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, word, unit, confused_with, mistake_type, user_answer, expected_answer, utc_now_iso()),
        )
        conn.commit()


def get_mistake_notebook(user_id: str, limit: int = 20) -> list[dict]:
    uid = str(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT word, unit, confused_with, mistake_type, user_answer, expected_answer, created_at
            FROM vocab_mistakes
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (uid, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_confused_pairs(user_id: str) -> list[str]:
    uid = str(user_id)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT word, confused_with, COUNT(*) as cnt
            FROM vocab_mistakes
            WHERE user_id = ? AND confused_with != ''
            GROUP BY word, confused_with
            ORDER BY cnt DESC
            LIMIT 10
            """,
            (uid,),
        ).fetchall()
    return [f"{r['word']} / {r['confused_with']}" for r in rows]


# ═══════════════════════════════════════════════════════════════════════════
#  4. SESSION MANAGER
# ═══════════════════════════════════════════════════════════════════════════

def _get_session(user_id: str) -> Optional[dict]:
    uid = str(user_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM vocab_sessions WHERE user_id = ?", (uid,)
        ).fetchone()
    if not row:
        return None
    return {
        "user_id": row["user_id"],
        "unit": row["unit"],
        "word_list": json.loads(row["word_list"]),
        "current_word_idx": int(row["current_word_idx"]),
        "current_step": row["current_step"],
        "pending_answer": row["pending_answer"],
        "extra_data": json.loads(row["extra_data"]),
    }


def _save_session(session: dict):
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO vocab_sessions(user_id, unit, word_list, current_word_idx, current_step, pending_answer, extra_data, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                unit = excluded.unit,
                word_list = excluded.word_list,
                current_word_idx = excluded.current_word_idx,
                current_step = excluded.current_step,
                pending_answer = excluded.pending_answer,
                extra_data = excluded.extra_data,
                updated_at = excluded.updated_at
            """,
            (
                session["user_id"],
                session["unit"],
                json.dumps(session["word_list"]),
                session["current_word_idx"],
                session["current_step"],
                session.get("pending_answer", ""),
                json.dumps(session.get("extra_data", {})),
                utc_now_iso(),
            ),
        )
        conn.commit()


def _delete_session(user_id: str):
    uid = str(user_id)
    with get_conn() as conn:
        conn.execute("DELETE FROM vocab_sessions WHERE user_id = ?", (uid,))
        conn.commit()


def _should_skip_step(step: str, skill_score: float) -> bool:
    """Adaptive difficulty: skip easy steps for well-known words."""
    if skill_score >= 0.8 and step == "intro":
        return True
    return False


def _build_word_order(user_id: str, unit_data: dict) -> list[str]:
    """Order words: weakest first, unseen words at the beginning."""
    skills = get_skill_graph(user_id, unit_data["unit"])
    words = [w["word"] for w in unit_data["words"]]

    unseen = [w for w in words if w.lower() not in skills]
    seen = [w for w in words if w.lower() in skills]
    seen.sort(key=lambda w: skills.get(w.lower(), 0.0))

    return unseen + seen


def start_session(user_id: str, unit_name: str) -> dict:
    """Start or resume a vocab learning session. Returns the first step message."""
    uid = str(user_id)
    unit_data = get_unit(unit_name)
    if not unit_data:
        return {"error": f"Unit '{unit_name}' not found. Available: {', '.join(get_unit_names())}"}

    # Check for existing session
    existing = _get_session(uid)
    if existing and existing["unit"] == unit_name:
        return get_current_step(uid)

    word_order = _build_word_order(uid, unit_data)

    session = {
        "user_id": uid,
        "unit": unit_name,
        "word_list": word_order,
        "current_word_idx": 0,
        "current_step": STEPS[0],
        "pending_answer": "",
        "extra_data": {},
    }
    _save_session(session)

    return get_current_step(uid)


def start_single_word_session(user_id: str, word: str, definition: str, example: str, translation: str) -> dict:
    """Start a session for a single word outside a predefined unit."""
    uid = str(user_id)
    unit_name = "custom"
    
    # Store custom word data in extra_data so get_current_step can access it
    custom_word = {
        "word": word,
        "definition": definition,
        "example": example,
        "translation": translation,
        "mini_story": f"Let's learn the word {word}."
    }

    session = {
        "user_id": uid,
        "unit": unit_name,
        "word_list": [word],
        "current_word_idx": 0,
        "current_step": STEPS[0],
        "pending_answer": "",
        "extra_data": {"custom_word": custom_word},
    }
    _save_session(session)

    return get_current_step(uid)


def get_current_step(user_id: str) -> dict:
    """Returns the message for the current step, or session-complete status."""
    uid = str(user_id)
    session = _get_session(uid)
    if not session:
        return {"error": "No active session. Use /learn <unit> to start."}

    unit_data = None
    unit_words = []
    if session["unit"] != "custom":
        unit_data = get_unit(session["unit"])
        if not unit_data:
            _delete_session(uid)
            return {"error": "Unit not found."}
        unit_words = unit_data["words"]
    else:
        # Fallback words for custom unit activities (Error detect, gap fill)
        unit_words = [session["extra_data"]["custom_word"], {"word": "something"}, {"word": "other"}]

    word_list = session["word_list"]
    idx = session["current_word_idx"]

    # Session complete?
    if idx >= len(word_list):
        # Try memory recall before finishing
        if session["current_step"] != "memory_recall_done":
            recall = gen_memory_recall(uid, session["unit"])
            if recall:
                msg, answer = recall
                session["current_step"] = "memory_recall"
                session["pending_answer"] = answer or ""
                _save_session(session)
                return {"message": msg, "step": "memory_recall"}

        _delete_session(uid)
        skills = get_skill_graph(uid, session["unit"])
        skill_text = "\n".join(
            f"  {'🟢' if v >= 0.7 else '🟡' if v >= 0.4 else '🔴'} {k}: {v:.0%}"
            for k, v in sorted(skills.items(), key=lambda x: -x[1])
        )
        return {
            "message": (
                f"🎉 *Session Complete!*\n\n"
                f"Unit: *{session['unit']}*\n\n"
                f"📊 Your skill scores:\n{skill_text}\n\n"
                f"Use /learn {session['unit']} to practice weak words again!"
            ),
            "step": "complete",
        }

    current_word = word_list[idx]
    
    # Custom word handling
    if session["unit"] == "custom" and "custom_word" in session["extra_data"]:
        word_data = session["extra_data"]["custom_word"]
    else:
        word_data = get_word_data(session["unit"], current_word)
        
    if not word_data:
        # Skip broken word
        session["current_word_idx"] = idx + 1
        _save_session(session)
        return get_current_step(uid)

    step = session["current_step"]
    # Backward compatibility for older sessions.
    if step in {"visual", "error_detect"}:
        step = "sentence_practice"
        session["current_step"] = step
        _save_session(session)

    # Adaptive: check if we should skip this step
    skills = get_skill_graph(uid, session["unit"])
    word_skill = skills.get(current_word.lower(), 0.0)
    if _should_skip_step(step, word_skill):
        return _advance_step(uid, session)

    # Generate step content
    if step == "intro":
        msg, answer = gen_introduction(word_data)
    elif step == "sentence_practice":
        msg, answer = gen_sentence_practice(word_data)
    elif step == "gap_fill":
        msg, answer = gen_gap_fill(word_data, unit_words)
    elif step == "personal":
        msg, answer = gen_personal_question(word_data)
    elif step == "memory_recall":
        recall = gen_memory_recall(uid, session["unit"])
        if recall:
            msg, answer = recall
        else:
            return _advance_step(uid, session)
    else:
        return _advance_step(uid, session)

    session["pending_answer"] = answer or ""
    _save_session(session)

    # Progress indicator
    total_words = len(word_list)
    progress_bar = f"[{idx + 1}/{total_words}] "
    step_label = step.replace("_", " ").title()
    header = f"📍 {progress_bar}Word: *{current_word}* | Step: {step_label}\n\n"

    return {
        "message": header + msg,
        "step": step,
        "word": current_word,
        "pronunciation_text": str(word_data.get("word", current_word)).strip(),
        "youglish_url": _youglish_us_url(word_data.get("word", current_word)),
    }


def _advance_step(user_id: str, session: dict) -> dict:
    """Move to next step or next word."""
    step = session["current_step"]

    if step == "memory_recall":
        session["current_step"] = "memory_recall_done"
        session["current_word_idx"] = len(session["word_list"])  # force end
        _save_session(session)
        return get_current_step(user_id)

    try:
        step_idx = STEPS.index(step)
    except ValueError:
        step_idx = len(STEPS) - 1

    next_idx = step_idx + 1
    if next_idx < len(STEPS) and STEPS[next_idx] != "done":
        session["current_step"] = STEPS[next_idx]
        _save_session(session)
        return get_current_step(user_id)
    else:
        # Move to next word
        session["current_word_idx"] += 1
        session["current_step"] = STEPS[0]
        session["pending_answer"] = ""
        _save_session(session)
        return get_current_step(user_id)


def submit_answer(user_id: str, answer: str) -> dict:
    """Process user answer for the current step."""
    uid = str(user_id)
    session = _get_session(uid)
    if not session:
        return {"error": "No active session. Use /learn <unit> to start."}

    step = session["current_step"]
    expected = session["pending_answer"]
    word_list = session["word_list"]
    idx = session["current_word_idx"]
    current_word = word_list[idx] if idx < len(word_list) else ""
    unit = session["unit"]
    normalized_input = _normalize_text(answer)

    # Steps that accept any input (just "ok" or free-form)
    if step == "intro":
        return _advance_step(uid, session)

    if step == "sentence_practice":
        sentences = _extract_sentences(answer)
        if len(sentences) < 3:
            return {
                "message": (
                    f"✍️ Please write exactly 3 sentences using '{current_word}'.\n"
                    f"Send them one per line."
                ),
                "step": step,
                "correct": False,
                "retry": True,
            }

        if unit == "custom":
            word_data = session.get("extra_data", {}).get("custom_word")
        else:
            word_data = get_word_data(unit, current_word)

        feedback = _evaluate_sentence_practice(sentences, current_word, word_data)
        update_skill(uid, unit, current_word, True)

        result = _advance_step(uid, session)
        result["feedback"] = feedback
        return result

    if step == "personal":
        # AI evaluates the personal answer
        word_data = get_word_data(unit, current_word)
        feedback = _evaluate_personal(answer, current_word, word_data)
        update_skill(uid, unit, current_word, True)  # participation counts

        result = _advance_step(uid, session)
        result["feedback"] = feedback
        return result

    # Optional continue input after a wrong attempt ("Type ok to continue").
    if normalized_input in _CONTINUE_INPUTS:
        return _advance_step(uid, session)

    # Steps with expected answers: error_detect, gap_fill, memory_recall
    is_correct = _check_answer(answer, expected, step)

    if is_correct:
        update_skill(uid, unit, current_word, True)
        result = _advance_step(uid, session)
        result["feedback"] = f"✅ Correct! Well done!"
        return result
    else:
        update_skill(uid, unit, current_word, False)
        record_vocab_mistake(
            uid,
            current_word,
            unit,
            user_answer=answer,
            expected_answer=expected,
        )

        # Give hint and let them try again or move on
        return {
            "message": (
                f"❌ Not quite right.\n\n"
                f"Your answer: {answer}\n"
                f"Expected: {expected}\n\n"
                f"Type ok to continue or try again."
            ),
            "step": step,
            "correct": False,
            "retry": True,
        }


def skip_step(user_id: str) -> dict:
    """Skip the current step."""
    uid = str(user_id)
    session = _get_session(uid)
    if not session:
        return {"error": "No active session."}
    return _advance_step(uid, session)


def _check_answer(user_answer: str, expected: str, step: str) -> bool:
    """Flexible answer checking."""
    user_clean = _normalize_text(user_answer)
    expected_clean = _normalize_text(_normalize_expected_answer(expected))
    if not expected_clean:
        return False

    # Exact match
    if user_clean == expected_clean:
        return True

    # Contained match (for short answers)
    if len(expected_clean.split()) <= 3:
        if expected_clean in user_clean:
            return True

    user_words = set(_tokenize(user_clean))
    expected_words = set(_tokenize(expected_clean))

    # Keyword match: supports answers like "He is my brother." for "my brother".
    expected_keywords = [w for w in expected_words if w not in _FILLER_WORDS]
    if expected_keywords and all(w in user_words for w in expected_keywords):
        return True

    # For error detection, check if the corrected version is close enough
    if step == "error_detect":
        if user_words == expected_words:
            return True
        common = user_words & expected_words
        total = user_words | expected_words
        if total and len(common) / len(total) >= 0.8:
            return True

    return False


def _normalize_expected_answer(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    # Remove common wrappers produced by LLM template-style outputs.
    text = text.strip("`*_ ")
    text = re.sub(r"^\[(.*)]$", r"\1", text)
    text = re.sub(r'^"(.*)"$', r"\1", text)
    text = re.sub(r"^'(.*)'$", r"\1", text)
    # Drop assistant-side notes that are not part of the target sentence.
    text = re.sub(r"\(\s*no\s+change\s+needed[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\(\s*unchanged[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\(\s*already\s+correct[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _normalize_text(value: str) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("’", "'")
    text = text.strip("`*_ ")
    text = re.sub(r"[.!?,;:]+$", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _tokenize(value: str) -> list[str]:
    raw_tokens = re.findall(r"[a-zA-Z']+", value)
    tokens: list[str] = []
    for token in raw_tokens:
        clean = token.strip("'")
        if clean.endswith("'s"):
            clean = clean[:-2]
        if clean:
            tokens.append(clean)
    return tokens


def _subject_hint_for_personal_answer(answer: str) -> str | None:
    tokens = _tokenize(_normalize_text(answer))
    if not tokens:
        return None
    if tokens[0] in _PERSONAL_PRONOUNS:
        return None
    if tokens[0] in {"yes", "no"} and len(tokens) > 1 and tokens[1] in _PERSONAL_PRONOUNS:
        return None
    if tokens[0] not in _COMMON_VERB_STARTERS:
        return None

    base = re.sub(r"\s+", " ", str(answer or "").strip()).strip("`*_ ").rstrip(".!?")
    if not base:
        return None
    fixed = f"I {base}"
    fixed = fixed[0].upper() + fixed[1:]
    return f'Great answer. Small fix: add a subject: "{fixed}."'


def _clean_personal_feedback(raw_feedback: str, answer: str) -> str:
    feedback = str(raw_feedback or "").strip()
    if not feedback:
        return _subject_hint_for_personal_answer(answer) or "Great answer. Keep going."

    normalized_quotes = (
        feedback.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    )
    if "instead of" in normalized_quotes.lower():
        quoted = re.findall(r'"([^"]+)"', normalized_quotes)
        if len(quoted) < 2:
            quoted = re.findall(r"'([^']+)'", normalized_quotes)
        if len(quoted) >= 2 and _normalize_text(quoted[0]) == _normalize_text(quoted[1]):
            return _subject_hint_for_personal_answer(answer) or "Great answer. Keep going."

    return feedback


def _extract_sentences(value: str) -> list[str]:
    text = str(value or "").replace("\r", "\n")
    rows = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        line = re.sub(r"^\d+[\)\.\-:]\s*", "", line)
        if line:
            rows.append(line)
    if len(rows) >= 3:
        return rows[:3]

    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()]
    cleaned = []
    for part in parts:
        line = re.sub(r"^\d+[\)\.\-:]\s*", "", part).strip()
        if line:
            cleaned.append(line)
    return cleaned[:3]


def _contains_past_time_marker(normalized_sentence: str) -> bool:
    if re.search(r"\b(19|20)\d{2}\b", normalized_sentence):
        return True
    markers = {"yesterday", "last", "ago", "when i was"}
    return any(marker in normalized_sentence for marker in markers)


def _replace_get_married_with_got(sentence: str) -> str:
    return re.sub(r"\bget married\b", "got married", sentence, count=1, flags=re.IGNORECASE)


def _insert_missing_in_before_year(sentence: str) -> str:
    text = str(sentence or "")
    if not re.search(r"\b(19|20)\d{2}\b", text):
        return text
    if re.search(r"\b(in|since|before|after)\s+(19|20)\d{2}\b", text, flags=re.IGNORECASE):
        return text
    return re.sub(r"\b((19|20)\d{2})\b", r"in \1", text, count=1)


def _normalize_sentence_output(sentence: str) -> str:
    text = re.sub(r"\s+", " ", str(sentence or "").strip())
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    if text[-1] not in ".!?":
        text += "."
    return text


def _build_sentence_report(
    idx: int,
    student: str,
    status: str,
    structure_msg: str,
    grammar_msg: str,
    spelling_msg: str,
    natural_msg: str,
    correction: str,
    better_sentence: str = "",
) -> str:
    report = (
        f"{idx}️⃣\n\n"
        f"Student:\n{student}\n\n"
        f"Status: {status}\n\n"
        f"Structure:\n{structure_msg}\n\n"
        f"Grammar:\n{grammar_msg}\n\n"
        f"Spelling:\n{spelling_msg}\n\n"
        f"Natural usage:\n{natural_msg}\n\n"
        f"Correction:\n{correction}"
    )
    if better_sentence:
        report += f"\n\nBetter sentence:\n{better_sentence}"
    return report


def _generate_sentence_examples(word: str, definition: str) -> list[str]:
    prompt = (
        f"Generate exactly 3 short natural example sentences using '{word}' ({definition}).\n"
        f"Return only this format:\n"
        f"1) ...\n"
        f"2) ...\n"
        f"3) ..."
    )
    raw = ask_ai(prompt, task_type="short_explanation", prefer_cloud=False).strip()
    lines = [line.strip() for line in raw.splitlines() if line.strip()]

    examples: list[str] = []
    for line in lines:
        cleaned = re.sub(r"^\d+[\)\.]\s*", "", line).strip()
        if cleaned:
            examples.append(cleaned)
        if len(examples) == 3:
            break

    if len(examples) == 3:
        return examples

    return [
        f"I use '{word}' every day.",
        f"We often practice '{word}' in class.",
        f"Can you make a sentence with '{word}'?",
    ]


def _evaluate_get_married_sentence(sentence: str, idx: int) -> str:
    student = _normalize_sentence_output(sentence)
    normalized = _normalize_text(student)

    status = "Correct"
    structure_msg = "✅ Correct."
    grammar_msg = "✅ Correct."
    spelling_msg = "✅ Correct."
    natural_msg = "Natural."
    correction = student
    better_sentence = ""

    if re.search(r"\b(19|20)\d{2}\b", normalized) and not re.search(
        r"\b(in|since|before|after)\s+(19|20)\d{2}\b", normalized
    ):
        status = "Incorrect"
        structure_msg = "❌ Missing preposition before year. Use 'in'."
        correction = _insert_missing_in_before_year(correction)

    if "get married" in normalized and _contains_past_time_marker(normalized):
        status = "Incorrect"
        grammar_msg = "❌ Past time marker detected. Use Past Simple: got married."
        correction = _replace_get_married_with_got(correction)
    elif normalized.startswith("i get married"):
        status = "Incorrect"
        grammar_msg = (
            "❌ In most contexts this form is wrong. "
            "Use 'I got married.' or 'I am getting married.'"
        )
        correction = "I got married."

    if re.search(r"(?<!^)\bMarried\b", student):
        status = "Incorrect"
        spelling_msg = "❌ Capitalization error: use 'married'."
        correction = re.sub(r"(?<!^)\bMarried\b", "married", correction)

    if re.search(r"\bi got married to my (wife|husband)\b", normalized):
        natural_msg = "Slightly unnatural."
        better_sentence = "I got married in 2017."

    correction = _normalize_sentence_output(correction)
    return _build_sentence_report(
        idx=idx,
        student=student,
        status=status,
        structure_msg=structure_msg,
        grammar_msg=grammar_msg,
        spelling_msg=spelling_msg,
        natural_msg=natural_msg,
        correction=correction,
        better_sentence=better_sentence,
    )


def _evaluate_get_married_sentences(sentences: list[str], word_data: dict | None) -> str:
    reports = [_evaluate_get_married_sentence(sentence, idx) for idx, sentence in enumerate(sentences, start=1)]

    rule_table = (
        "Головне правило\n"
        "Форма | Коли використовувати\n"
        "get married | загальна дія / майбутнє\n"
        "got married | минуле\n"
        "be married | стан (одружений)"
    )

    definition = word_data["definition"] if word_data else "marriage event"
    examples = _generate_sentence_examples("get married", definition)
    examples_text = "\n".join(f"{i + 1}) {ex}" for i, ex in enumerate(examples))

    return "\n\n".join(reports) + "\n\n" + rule_table + "\n\n" + "Твої приклади:\n" + examples_text


def _is_sentence_practice_format_ok(text: str) -> bool:
    payload = str(text or "")
    required = ["Structure:", "Grammar:", "Spelling:", "Correction:"]
    return all(payload.count(marker) >= 3 for marker in required)


def _fallback_sentence_practice_feedback(sentences: list[str], word: str, word_data: dict | None) -> str:
    rows = []
    for idx, sentence in enumerate(sentences, start=1):
        student = _normalize_sentence_output(sentence)
        rows.append(
            _build_sentence_report(
                idx=idx,
                student=student,
                status="Needs review",
                structure_msg="⚠️ Review needed.",
                grammar_msg="⚠️ Review needed.",
                spelling_msg="⚠️ Review needed.",
                natural_msg="Needs review.",
                correction=student,
            )
        )

    examples = [
        f"I use {word} every day.",
        f"We talked about {word} in class.",
        f"She wants to improve her {word} skills.",
    ]
    examples_text = "\n".join(f"{i + 1}) {ex}" for i, ex in enumerate(examples))
    return "\n\n".join(rows) + "\n\n" + "Твої приклади:\n" + examples_text


def _evaluate_sentence_practice(sentences: list[str], word: str, word_data: dict | None) -> str:
    normalized_word = _normalize_text(word)
    if normalized_word == "get married":
        return _evaluate_get_married_sentences(sentences, word_data)

    definition = word_data["definition"] if word_data else word
    formatted = "\n".join(f"{idx + 1}. {s}" for idx, s in enumerate(sentences))
    prompt = (
        f"Evaluate 3 student English sentences that should use '{word}' ({definition}).\n"
        f"Be strict and concise. Always provide a corrected sentence.\n\n"
        f"Student sentences:\n{formatted}\n\n"
        f"Return 3 blocks in order (1️⃣, 2️⃣, 3️⃣) with this exact field set:\n"
        f"Student:\n"
        f"Status: Correct/Incorrect\n"
        f"Structure:\n"
        f"Grammar:\n"
        f"Spelling:\n"
        f"Natural usage: Natural/Slightly unnatural/Unnatural\n"
        f"Correction:\n\n"
        f"Then add:\n"
        f"Your examples:\n"
        f"1) ...\n"
        f"2) ...\n"
        f"3) ..."
    )
    response = ask_ai(prompt, task_type="grammar_reasoning", prefer_cloud=True).strip()
    if not response or response.lower().startswith("llm request failed"):
        return _fallback_sentence_practice_feedback(sentences, word, word_data)
    if not _is_sentence_practice_format_ok(response):
        return _fallback_sentence_practice_feedback(sentences, word, word_data)
    return response


def _evaluate_personal(answer: str, word: str, word_data: dict | None) -> str:
    """Use AI to evaluate & respond to a personal answer."""
    definition = word_data["definition"] if word_data else word
    prompt = (
        f"You are a friendly English tutor. The student answered a personal question "
        f"about '{word}' ({definition}).\n\n"
        f"Student's answer: \"{answer}\"\n\n"
        f"Give a very short, encouraging response (2-3 sentences max). "
        f"If there are grammar mistakes, correct them gently. "
        f"Then say something positive about their answer."
    )
    raw_feedback = ask_ai(prompt, task_type="short_explanation", prefer_cloud=False)
    return _clean_personal_feedback(raw_feedback, answer)


# ═══════════════════════════════════════════════════════════════════════════
#  5. DAILY MISSION HELPERS
# ═══════════════════════════════════════════════════════════════════════════

def get_daily_vocab_stats(user_id: str) -> dict:
    """Return today's vocab learning stats."""
    uid = str(user_id)
    today = utc_now_iso()[:10]  # YYYY-MM-DD
    with get_conn() as conn:
        # Words practiced today
        row = conn.execute(
            """
            SELECT COUNT(DISTINCT word) as cnt
            FROM vocab_skills
            WHERE user_id = ? AND last_seen LIKE ?
            """,
            (uid, f"{today}%"),
        ).fetchone()
        words_today = int(row["cnt"]) if row else 0

        # Mistakes today
        row2 = conn.execute(
            """
            SELECT COUNT(*) as cnt
            FROM vocab_mistakes
            WHERE user_id = ? AND created_at LIKE ?
            """,
            (uid, f"{today}%"),
        ).fetchone()
        mistakes_today = int(row2["cnt"]) if row2 else 0

    return {
        "words_practiced": words_today,
        "mistakes_today": mistakes_today,
    }


def end_session(user_id: str):
    """Forcefully end any active session."""
    _delete_session(str(user_id))


























