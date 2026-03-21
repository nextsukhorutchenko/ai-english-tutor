import os
import time
from pathlib import Path

from telegram import Update
from telegram.ext import ContextTypes

from agents import ask_ai, ask_ai_json
from config import MAX_LLM_INPUT_CHARS
from course_loader import get_lesson, grade_task_answer
from course_rag import query_course
from curriculum_agent import generate_plan
from error_agent import analyze_error
from graph import app as langgraph_app
from logging_utils import get_logger
from pronunciation import score_pronunciation
from progress import (
    add_mistake,
    complete_lesson,
    get_mastery_average,
    get_mastery_snapshot,
    get_progress,
    get_recent_mistakes,
    record_attempt,
    update_course_progress,
)
from repetition import get_due_cards, get_due_words, grade_review
from schemas import IsQuestion

from .utils import enforce_input_limit, is_rate_limited, md_escape, run_sync, sanitize_ai_reply
from .vocab import handle_vocab_session_message


LOG = get_logger(__name__)
_QUESTION_PREFIXES = (
    "what",
    "why",
    "how",
    "when",
    "where",
    "which",
    "can ",
    "could ",
    "should ",
    "do i",
    "does ",
    "is ",
    "are ",
    "am ",
    "explain",
    "help",
)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "Hello! I am your AI English Tutor.\n\n"
        "Vocabulary Engine:\n"
        "/learn <unit> - Start vocabulary lesson\n"
        "/units - Available vocabulary units\n"
        "/skills - Your skill scores\n"
        "/mistakes - Your mistake notebook\n"
        "/mission - Daily mission\n\n"
        "Course commands:\n"
        "/courses - View available courses\n"
        "/start_course <level> - Start a course\n"
        "/continue - Continue active course\n"
        "/restart - Restart active lesson\n\n"
        "Learning tools:\n"
        "/vocab <word> - Learn a word + SRS\n"
        "/review - Review due words\n"
        "/grade <word> <0-5> - Grade recall\n"
        "/grammar - Grammar practice\n"
        "/check <sentence> - Check errors\n"
        "/talk - Conversation mode\n"
        "/plan - Weekly plan\n"
        "/today - Daily mission\n"
        "/progress - Learning stats\n\n"
        "You can also send text or voice messages."
    )
    await update.message.reply_text(msg)


async def courses_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Available levels: A1, A2, B1, B2\nUse /start_course <level>")


def _resolve_media_path(folder: str, filename: str) -> Path | None:
    if not filename:
        return None
    candidate = str(filename).strip()
    # Reject absolute paths and path traversal; media names must be simple filenames.
    if os.path.isabs(candidate) or Path(candidate).name != candidate:
        return None
    base = Path(folder).resolve()
    target = (base / candidate).resolve()
    if target.parent != base or not target.exists():
        return None
    return target


async def _send_media(bot, chat_id, folder: str, filename: str, method: str):
    path = _resolve_media_path(folder, filename)
    if not path:
        if filename:
            LOG.warning("media_file_not_found_or_unsafe folder=%s filename=%s", folder, filename)
        return

    with path.open("rb") as media_file:
        if method == "audio":
            await bot.send_audio(chat_id=chat_id, audio=media_file)
        elif method == "video":
            await bot.send_video(chat_id=chat_id, video=media_file)
        elif method == "photo":
            await bot.send_photo(chat_id=chat_id, photo=media_file)


async def show_current_task(update: Update, user_id):
    prog = await run_sync(get_progress, user_id)
    course = prog.get("course")
    lesson_id = prog.get("lesson")
    question_idx = prog.get("question")

    if not course:
        await update.message.reply_text("No active course. Use /courses and /start_course A1")
        return

    lesson_data = await run_sync(get_lesson, course, lesson_id)
    if not lesson_data:
        await update.message.reply_text(f"Lesson {lesson_id} not found.")
        return

    if question_idx >= len(lesson_data):
        await run_sync(complete_lesson, user_id)
        await run_sync(update_course_progress, user_id, course, lesson_id + 1, 0)
        await update.message.reply_text("Lesson completed. Next lesson is ready. Use /continue.")
        return

    task = lesson_data[question_idx]
    task_type = task.get("type", "task")

    msg = f"Lesson {lesson_id} | Question {question_idx + 1}/{len(lesson_data)}\n\n"
    if task_type == "theory":
        msg += f"Theory:\n{task.get('question')}\n\nType 'continue' to move on."
    elif task_type == "pronunciation":
        msg += f"Pronunciation task:\n{task.get('question')}\n\nSend a voice message with your pronunciation attempt."
    else:
        msg += f"{task_type.capitalize()}:\n{task.get('question')}"
        if task.get("options"):
            msg += f"\n\nOptions:\n{task.get('options')}"

    await update.message.reply_text(msg)

    bot = update.get_bot()
    chat_id = update.effective_chat.id
    await _send_media(bot, chat_id, "audio", task.get("audio", ""), "audio")
    await _send_media(bot, chat_id, "video", task.get("video", ""), "video")
    await _send_media(bot, chat_id, "images", task.get("images", ""), "photo")


async def start_course_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not context.args:
        await update.message.reply_text("Usage: /start_course A1")
        return

    level = context.args[0].upper()
    context.user_data["mode"] = "course"
    prog = await run_sync(get_progress, user_id)
    if prog.get("course") != level:
        await run_sync(update_course_progress, user_id, level, 1, 0)
    await show_current_task(update, user_id)


async def continue_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "course"
    await show_current_task(update, update.effective_user.id)


async def restart_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = await run_sync(get_progress, user_id)
    if not prog.get("course"):
        await update.message.reply_text("No active course.")
        return
    await run_sync(update_course_progress, user_id, prog.get("course"), prog.get("lesson", 1), 0)
    await show_current_task(update, user_id)


async def grammar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_rate_limited(str(user_id)):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return
    prog = await run_sync(get_progress, user_id)
    result = await run_sync(
        langgraph_app.invoke,
        {"text": "grammar", "user_id": str(user_id), "intent": "grammar", "level": prog.get("level", "A1")},
    )
    await update.message.reply_text(sanitize_ai_reply(result.get("answer")))


async def talk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_rate_limited(str(user_id)):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return
    prog = await run_sync(get_progress, user_id)
    context.user_data["mode"] = "talk"
    text = " ".join(context.args) if context.args else "Let's talk."
    text, was_trimmed = enforce_input_limit(text)
    if was_trimmed:
        await update.message.reply_text("Message trimmed to keep response fast.")
    result = await run_sync(
        langgraph_app.invoke,
        {"text": text, "user_id": str(user_id), "intent": "talk", "level": prog.get("level", "A1")},
    )
    await update.message.reply_text(sanitize_ai_reply(result.get("answer")))


async def review_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    cards = await run_sync(get_due_cards, user_id, 20)
    if not cards:
        await update.message.reply_text("No words due today.")
        return

    lines = ["Due words:"]
    for card in cards:
        lines.append(
            f"- {card['word']} (interval={card['interval_days']}d, reps={card['repetitions']}, due={card['due_date']})"
        )
    lines.append("\nAfter self-check, run: /grade <word> <0-5>")
    await update.message.reply_text("\n".join(lines))


async def grade_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    if len(context.args) < 2:
        await update.message.reply_text("Usage: /grade <word> <0-5>")
        return

    word = context.args[0].strip().lower()
    try:
        quality = int(context.args[1])
    except ValueError:
        await update.message.reply_text("Quality must be an integer from 0 to 5.")
        return

    quality = max(0, min(5, quality))
    await run_sync(grade_review, user_id, word, quality)
    await update.message.reply_text(f"Saved review grade for '{word}' = {quality}.")


async def progress_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = await run_sync(get_progress, user_id)
    mastery_avg = await run_sync(get_mastery_average, user_id)
    due_count = len(await run_sync(get_due_words, str(user_id)))
    msg = (
        "Progress\n"
        f"Level: {prog['level']}\n"
        f"Course: {prog.get('course') or 'None'} | Lesson: {prog.get('lesson')}\n"
        f"Lessons completed: {prog['lessons_completed']}\n"
        f"Mistakes: {prog['mistakes_made']}\n"
        f"Words learned: {prog['words_learned']}\n"
        f"Average mastery: {mastery_avg:.2f}\n"
        f"Due reviews: {due_count}"
    )
    await update.message.reply_text(msg)


async def plan_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = await run_sync(get_progress, user_id)
    weak = [item["objective_id"] for item in await run_sync(get_mastery_snapshot, user_id, 5)]
    recent_mistakes = await run_sync(get_recent_mistakes, user_id, 7)
    plan = await run_sync(generate_plan, prog.get("level", "A1"), recent_mistakes, weak)
    await update.message.reply_text(plan)


async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_rate_limited(str(user_id)):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return
    if not context.args:
        await update.message.reply_text("Usage: /check <sentence>")
        return
    sentence = " ".join(context.args)
    sentence, was_trimmed = enforce_input_limit(sentence)
    if was_trimmed:
        await update.message.reply_text("Message trimmed to keep response fast.")
    level = (await run_sync(get_progress, user_id)).get("level", "A1")
    analysis = await run_sync(analyze_error, sentence, level)
    if "No mistakes found." not in analysis:
        await run_sync(add_mistake, user_id)
    await update.message.reply_text(sanitize_ai_reply(analysis))


async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    due = len(await run_sync(get_due_words, str(user_id)))
    weak = await run_sync(get_mastery_snapshot, user_id, 3)
    weak_text = ", ".join(item["objective_id"] for item in weak) if weak else "general fluency"
    msg = (
        "🎯 *Today's Mission*\n\n"
        f"📖 Due SRS reviews: {due}\n\n"
        "*Goals:*\n"
        "1️⃣ Learn 5 new vocabulary words\n"
        "2️⃣ Fix 3 mistakes\n"
        "3️⃣ Complete 1 dialogue\n"
        f"4️⃣ Focus: {md_escape(weak_text)}\n"
        "5️⃣ Send one voice message in English\n\n"
        "Use /learn <unit> to start!"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def _course_feedback(task: dict, student_answer: str, expected_answer: str, level: str, course: str, lesson_id: int):
    try:
        docs = await run_sync(
            query_course,
            f"Question: {task.get('question')} Expected: {expected_answer} Student: {student_answer}",
            2,
            course,
            lesson_id,
            task.get("type"),
        )
    except Exception:
        LOG.exception("course_feedback_rag_failed course=%s lesson=%s type=%s", course, lesson_id, task.get("type"))
        docs = []
    context_str = "\n".join(doc.page_content for doc in docs[:2]) if docs else ""

    prompt = f"""
You are an English tutor.
Level: {level}
Task: {task.get('question')}
Expected answer: {expected_answer}
Student answer: {student_answer}
Lesson explanation: {task.get('explanation')}
RAG context:
{context_str}

Give a short response:
1) Why it is wrong
2) Correct answer
3) One micro-tip
"""
    return await run_sync(ask_ai, prompt, task_type="short_explanation", prefer_cloud=False)


def _looks_like_question(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    lowered = value.lower()
    if "?" in value:
        return True
    if lowered.startswith(_QUESTION_PREFIXES):
        return True
    return False


async def _is_course_question(text: str) -> bool:
    value = str(text or "").strip()
    if not value:
        return False
    if _looks_like_question(value):
        return True
    # Most exercise answers are statements without question markers.
    if len(value) <= 200:
        return False
    if len(value) > MAX_LLM_INPUT_CHARS:
        return False

    prompt = f"""
Determine if the following message from a student is a question asking the tutor for explanation, help, or clarification about a mistake or lesson, or if it is just an answer to an English course exercise.
Message: "{text}"
"""
    try:
        res = await run_sync(
            ask_ai_json,
            prompt,
            IsQuestion,
            "",
            1,
            "question_classifier",
            False,
        )
        return res.is_question
    except Exception:
        return "?" in text


async def _answer_course_question(task: dict, user_question: str, expected_answer: str, level: str, course: str, lesson_id: int):
    try:
        docs = await run_sync(
            query_course,
            f"Task: {task.get('question')} Student Question: {user_question}",
            2,
            course,
            lesson_id,
            task.get("type"),
        )
    except Exception:
        LOG.exception("course_question_rag_failed course=%s lesson=%s type=%s", course, lesson_id, task.get("type"))
        docs = []
    context_str = "\n".join(doc.page_content for doc in docs[:2]) if docs else ""

    prompt = f"""
You are a helpful English tutor.
Level: {level}
Lesson context: {task.get('explanation', '')}
Current Task: {task.get('question')}
Expected answer is: {expected_answer}

RAG course context:
{context_str}

The student asked this question instead of answering the task:
"{user_question}"

Provide a highly relevant, friendly, and concise answer to the student's question. After answering, encourage them to attempt the task if they haven't yet, or state that they can type 'continue' to move on.
"""
    return await run_sync(ask_ai, prompt, task_type="long_form", prefer_cloud=True)


async def handle_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    voice_text: str | None = None,
    is_voice: bool = False,
):
    user_id = update.effective_user.id
    text = voice_text.strip() if voice_text else update.message.text.strip()
    text, was_trimmed = enforce_input_limit(text)

    if was_trimmed:
        await update.message.reply_text("Your message was too long and has been trimmed for faster processing.")

    if (not is_voice) and is_rate_limited(str(user_id)):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return

    if await handle_vocab_session_message(update, context, text):
        return

    mode = context.user_data.get("mode", "course")
    prog = await run_sync(get_progress, user_id)
    course = prog.get("course")

    if course and mode == "course":
        lesson_id = prog.get("lesson")
        question_idx = prog.get("question")
        lesson_data = await run_sync(get_lesson, course, lesson_id)

        if lesson_data and question_idx < len(lesson_data):
            task = lesson_data[question_idx]
            task_type = task.get("type", "")
            expected_answer = str(task.get("answer", "")).strip()
            level = prog.get("level", "A1")

            if text.lower() in {"continue", "next"}:
                await run_sync(update_course_progress, user_id, course, lesson_id, question_idx + 1)
                await show_current_task(update, user_id)
                return

            if await _is_course_question(text):
                ai_reply = await _answer_course_question(task, text, expected_answer, level, course, lesson_id)
                await update.message.reply_text(sanitize_ai_reply(ai_reply))
                return

            if task_type == "pronunciation":
                if not is_voice:
                    await update.message.reply_text("Please answer this pronunciation task with a voice message.")
                    return
                pron = score_pronunciation(expected_answer, text)
                is_correct = pron["score"] >= 80
                await run_sync(
                    record_attempt,
                    user_id,
                    course,
                    lesson_id,
                    question_idx,
                    task_type,
                    expected_answer,
                    text,
                    is_correct,
                    "pronunciation" if not is_correct else "none",
                    0,
                    task.get("objective_id"),
                )
                if is_correct:
                    await update.message.reply_text(f"Pronunciation score: {pron['score']}/100. Great job.")
                    await run_sync(update_course_progress, user_id, course, lesson_id, question_idx + 1)
                    await show_current_task(update, user_id)
                else:
                    await run_sync(add_mistake, user_id)
                    missing = ", ".join(pron["missing_words"][:5]) if pron["missing_words"] else "none"
                    await update.message.reply_text(
                        f"Pronunciation score: {pron['score']}/100.\n"
                        f"{pron['message']}\n"
                        f"Missing words: {missing}\n"
                        f"Target phrase: {expected_answer}"
                    )
                return

            if task_type == "theory" or not expected_answer:
                await run_sync(
                    record_attempt,
                    user_id,
                    course,
                    lesson_id,
                    question_idx,
                    task_type,
                    expected_answer,
                    text,
                    True,
                    "none",
                    0,
                    task.get("objective_id"),
                )
                await run_sync(update_course_progress, user_id, course, lesson_id, question_idx + 1)
                await show_current_task(update, user_id)
                return

            started = time.perf_counter()
            grade = await run_sync(grade_task_answer, task, text, level)
            latency_ms = int((time.perf_counter() - started) * 1000)

            await run_sync(
                record_attempt,
                user_id,
                course,
                lesson_id,
                question_idx,
                task_type,
                expected_answer,
                text,
                grade.correct,
                grade.error_type,
                latency_ms,
                task.get("objective_id"),
            )

            if grade.correct:
                feedback = "Correct."
                if grade.score < 100:
                    feedback = f"Accepted ({grade.score}/100). {grade.feedback}"
                await update.message.reply_text(feedback)
                await run_sync(update_course_progress, user_id, course, lesson_id, question_idx + 1)
                await show_current_task(update, user_id)
            else:
                await run_sync(add_mistake, user_id)
                ai_feedback = await _course_feedback(task, text, expected_answer, level, course, lesson_id)
                await update.message.reply_text(sanitize_ai_reply(ai_feedback))
            return

    level = prog.get("level", "A1")
    intent = "talk" if mode == "talk" else ""
    state = {
        "text": text,
        "user_id": str(user_id),
        "intent": intent,
        "level": level,
        "mistakes_count": await run_sync(get_recent_mistakes, user_id, 7),
    }
    result = await run_sync(langgraph_app.invoke, state)
    await update.message.reply_text(sanitize_ai_reply(result.get("answer"), "I do not understand."))
