import asyncio
import os
import time

from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

from agents import ask_ai
from config import TELEGRAM_BOT_TOKEN
from course_loader import get_lesson, grade_task_answer
from course_rag import query_course
from curriculum_agent import generate_plan
from error_agent import analyze_error
from graph import app as langgraph_app
from pronunciation import score_pronunciation
from progress import (
    add_mistake,
    complete_lesson,
    get_mastery_average,
    get_mastery_snapshot,
    get_progress,
    get_recent_mistakes,
    learn_word,
    record_attempt,
    update_course_progress,
)
from rag_memory import save_word
from repetition import get_due_cards, get_due_words, grade_review, schedule
from tts import text_to_speech
from voice import speech_to_text


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "Hello! I am your AI English Tutor.\n\n"
        "Core commands:\n"
        "/courses - View available courses\n"
        "/start_course <level> - Start a course (e.g., A1)\n"
        "/continue - Continue your active course\n"
        "/restart - Restart your active lesson\n\n"
        "Learning commands:\n"
        "/vocab <word> - Learn a word and add to SRS\n"
        "/review - Review due words\n"
        "/grade <word> <0-5> - Grade your recall after review\n"
        "/grammar - Personalized grammar practice\n"
        "/check <sentence> - Analyze sentence mistakes\n"
        "/talk <message> - Conversation mode\n"
        "/plan - Personalized weekly plan\n"
        "/today - Daily mission\n"
        "/progress - Learning stats\n\n"
        "You can also send text or voice messages."
    )
    await update.message.reply_text(msg)


async def courses_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Available levels: A1, A2, B1, B2\nUse /start_course <level>")


async def _send_media(bot, chat_id, folder: str, filename: str, method: str):
    if not filename:
        return
    path = os.path.join(folder, filename)
    if not os.path.exists(path):
        return
    with open(path, "rb") as media_file:
        if method == "audio":
            await bot.send_audio(chat_id=chat_id, audio=media_file)
        elif method == "video":
            await bot.send_video(chat_id=chat_id, video=media_file)
        elif method == "photo":
            await bot.send_photo(chat_id=chat_id, photo=media_file)


async def show_current_task(update: Update, user_id):
    prog = get_progress(user_id)
    course = prog.get("course")
    lesson_id = prog.get("lesson")
    question_idx = prog.get("question")

    if not course:
        await update.message.reply_text("No active course. Use /courses and /start_course A1")
        return

    lesson_data = get_lesson(course, lesson_id)
    if not lesson_data:
        await update.message.reply_text(f"Lesson {lesson_id} not found.")
        return

    if question_idx >= len(lesson_data):
        complete_lesson(user_id)
        update_course_progress(user_id, course, lesson_id + 1, 0)
        await update.message.reply_text("Lesson completed. Next lesson is ready. Use /continue.")
        return

    task = lesson_data[question_idx]
    task_type = task.get("type", "task")

    msg = f"Lesson {lesson_id} | Question {question_idx + 1}/{len(lesson_data)}\n\n"
    if task_type == "theory":
        msg += f"Theory:\n{task.get('question')}\n\nType 'continue' to move on."
    elif task_type == "pronunciation":
        msg += (
            f"Pronunciation task:\n{task.get('question')}\n\n"
            "Send a voice message with your pronunciation attempt."
        )
    else:
        msg += f"{task_type.capitalize()}:\n{task.get('question')}"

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
    prog = get_progress(user_id)
    if prog.get("course") != level:
        update_course_progress(user_id, level, 1, 0)
    await show_current_task(update, user_id)


async def continue_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "course"
    await show_current_task(update, update.effective_user.id)


async def restart_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = get_progress(user_id)
    if not prog.get("course"):
        await update.message.reply_text("No active course.")
        return
    update_course_progress(user_id, prog.get("course"), prog.get("lesson", 1), 0)
    await show_current_task(update, user_id)


async def vocab_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not context.args:
        await update.message.reply_text("Usage: /vocab <word>")
        return

    word = " ".join(context.args)
    prog = get_progress(user_id)
    result = await asyncio.to_thread(
        langgraph_app.invoke,
        {"text": word, "user_id": str(user_id), "intent": "vocab", "level": prog.get("level", "A1")},
    )
    answer = result.get("answer", "Could not generate vocabulary explanation.")

    translation_hint = answer.splitlines()[0][:180] if answer else ""
    await asyncio.to_thread(save_word, str(user_id), word, translation_hint)
    await asyncio.to_thread(schedule, str(user_id), word)
    learn_word(user_id)

    await update.message.reply_text(answer)


async def grammar_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = get_progress(user_id)
    result = await asyncio.to_thread(
        langgraph_app.invoke,
        {"text": "grammar", "user_id": str(user_id), "intent": "grammar", "level": prog.get("level", "A1")},
    )
    await update.message.reply_text(result.get("answer", "Error while generating grammar tasks."))


async def talk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = get_progress(user_id)
    context.user_data["mode"] = "talk"
    text = " ".join(context.args) if context.args else "Let's talk."
    result = await asyncio.to_thread(
        langgraph_app.invoke,
        {"text": text, "user_id": str(user_id), "intent": "talk", "level": prog.get("level", "A1")},
    )
    await update.message.reply_text(result.get("answer", "Error in talk mode."))


async def review_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    cards = await asyncio.to_thread(get_due_cards, user_id, 20)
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
    await asyncio.to_thread(grade_review, user_id, word, quality)
    await update.message.reply_text(f"Saved review grade for '{word}' = {quality}.")


async def progress_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    prog = get_progress(user_id)
    mastery_avg = get_mastery_average(user_id)
    due_count = len(get_due_words(str(user_id)))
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
    prog = get_progress(user_id)
    weak = [x["objective_id"] for x in get_mastery_snapshot(user_id, limit=5)]
    recent_mistakes = get_recent_mistakes(user_id, days=7)
    plan = await asyncio.to_thread(
        generate_plan,
        prog.get("level", "A1"),
        recent_mistakes,
        weak,
    )
    await update.message.reply_text(plan)


async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not context.args:
        await update.message.reply_text("Usage: /check <sentence>")
        return
    sentence = " ".join(context.args)
    level = get_progress(user_id).get("level", "A1")
    analysis = await asyncio.to_thread(analyze_error, sentence, level)
    if "No mistakes found." not in analysis:
        add_mistake(user_id)
    await update.message.reply_text(analysis)


async def today_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    due = len(get_due_words(str(user_id)))
    weak = get_mastery_snapshot(user_id, limit=3)
    weak_text = ", ".join(item["objective_id"] for item in weak) if weak else "general fluency"
    msg = (
        "Today Mission\n"
        f"1) Review due words: {due}\n"
        "2) Complete 1 lesson step\n"
        f"3) Focus objective: {weak_text}\n"
        "4) Send one voice message in English"
    )
    await update.message.reply_text(msg)


async def _course_feedback(task: dict, student_answer: str, expected_answer: str, level: str, course: str, lesson_id: int):
    docs = await asyncio.to_thread(
        query_course,
        f"Question: {task.get('question')} Expected: {expected_answer} Student: {student_answer}",
        2,
        course,
        lesson_id,
        task.get("type"),
    )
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
    return await asyncio.to_thread(ask_ai, prompt)


async def handle_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    voice_text: str | None = None,
    is_voice: bool = False,
):
    user_id = update.effective_user.id
    text = voice_text.strip() if voice_text else update.message.text.strip()
    mode = context.user_data.get("mode", "course")
    prog = get_progress(user_id)

    course = prog.get("course")
    if course and mode == "course":
        lesson_id = prog.get("lesson")
        question_idx = prog.get("question")
        lesson_data = get_lesson(course, lesson_id)

        if lesson_data and question_idx < len(lesson_data):
            task = lesson_data[question_idx]
            task_type = task.get("type", "")
            expected_answer = str(task.get("answer", "")).strip()
            level = prog.get("level", "A1")

            if text.lower() in {"continue", "next"}:
                update_course_progress(user_id, course, lesson_id, question_idx + 1)
                await show_current_task(update, user_id)
                return

            if task_type == "pronunciation":
                if not is_voice:
                    await update.message.reply_text("Please answer this pronunciation task with a voice message.")
                    return
                pron = score_pronunciation(expected_answer, text)
                is_correct = pron["score"] >= 80
                record_attempt(
                    user_id,
                    course,
                    lesson_id,
                    question_idx,
                    task_type,
                    expected_answer,
                    text,
                    is_correct=is_correct,
                    error_type="pronunciation" if not is_correct else "none",
                    objective_id=task.get("objective_id"),
                )
                if is_correct:
                    await update.message.reply_text(f"Pronunciation score: {pron['score']}/100. Great job.")
                    update_course_progress(user_id, course, lesson_id, question_idx + 1)
                    await show_current_task(update, user_id)
                else:
                    add_mistake(user_id)
                    missing = ", ".join(pron["missing_words"][:5]) if pron["missing_words"] else "none"
                    await update.message.reply_text(
                        f"Pronunciation score: {pron['score']}/100.\n"
                        f"{pron['message']}\n"
                        f"Missing words: {missing}\n"
                        f"Target phrase: {expected_answer}"
                    )
                return

            if task_type == "theory" or not expected_answer:
                record_attempt(
                    user_id,
                    course,
                    lesson_id,
                    question_idx,
                    task_type,
                    expected_answer,
                    text,
                    is_correct=True,
                    objective_id=task.get("objective_id"),
                )
                update_course_progress(user_id, course, lesson_id, question_idx + 1)
                await show_current_task(update, user_id)
                return

            started = time.perf_counter()
            grade = await asyncio.to_thread(grade_task_answer, task, text, level)
            latency_ms = int((time.perf_counter() - started) * 1000)

            record_attempt(
                user_id,
                course,
                lesson_id,
                question_idx,
                task_type,
                expected_answer,
                text,
                is_correct=grade.correct,
                error_type=grade.error_type,
                latency_ms=latency_ms,
                objective_id=task.get("objective_id"),
            )

            if grade.correct:
                feedback = "Correct."
                if grade.score < 100:
                    feedback = f"Accepted ({grade.score}/100). {grade.feedback}"
                await update.message.reply_text(feedback)
                update_course_progress(user_id, course, lesson_id, question_idx + 1)
                await show_current_task(update, user_id)
            else:
                add_mistake(user_id)
                ai_feedback = await _course_feedback(task, text, expected_answer, level, course, lesson_id)
                await update.message.reply_text(ai_feedback)
            return

    # General routing outside active course mode.
    level = prog.get("level", "A1")
    intent = "talk" if mode == "talk" else ""
    state = {
        "text": text,
        "user_id": str(user_id),
        "intent": intent,
        "level": level,
        "mistakes_count": get_recent_mistakes(user_id, days=7),
    }
    result = await asyncio.to_thread(langgraph_app.invoke, state)
    await update.message.reply_text(result.get("answer", "I do not understand."))


async def send_voice_reply(update: Update, text: str):
    try:
        audio_path = f"temp_audio/reply_{update.effective_user.id}.mp3"
        await text_to_speech(text, audio_path)
        with open(audio_path, "rb") as audio_file:
            await update.get_bot().send_voice(chat_id=update.effective_chat.id, voice=audio_file)
    except Exception:
        await update.message.reply_text(text)


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    file_id = update.message.voice.file_id
    new_file = await context.bot.get_file(file_id)
    os.makedirs("temp_audio", exist_ok=True)
    file_path = f"temp_audio/{file_id}.ogg"
    await new_file.download_to_drive(file_path)

    text = await asyncio.to_thread(speech_to_text, file_path)
    if not text:
        await update.message.reply_text("I could not transcribe this voice message.")
        return

    await update.message.reply_text(f"I heard: {text}")
    if context.user_data.get("mode") == "talk":
        prog = get_progress(update.effective_user.id)
        state = {
            "text": text,
            "user_id": str(update.effective_user.id),
            "intent": "talk",
            "level": prog.get("level", "A1"),
            "mistakes_count": get_recent_mistakes(update.effective_user.id, days=7),
        }
        result = await asyncio.to_thread(langgraph_app.invoke, state)
        answer = result.get("answer", "")
        await update.message.reply_text(answer)
        await send_voice_reply(update, answer)
        return

    await handle_text(update, context, voice_text=text, is_voice=True)


def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN environment variable.")

    bot = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()

    bot.add_handler(CommandHandler("start", start_cmd))
    bot.add_handler(CommandHandler("courses", courses_cmd))
    bot.add_handler(CommandHandler("start_course", start_course_cmd))
    bot.add_handler(CommandHandler("continue", continue_cmd))
    bot.add_handler(CommandHandler("restart", restart_cmd))
    bot.add_handler(CommandHandler("vocab", vocab_cmd))
    bot.add_handler(CommandHandler("grammar", grammar_cmd))
    bot.add_handler(CommandHandler("talk", talk_cmd))
    bot.add_handler(CommandHandler("review", review_cmd))
    bot.add_handler(CommandHandler("grade", grade_cmd))
    bot.add_handler(CommandHandler("progress", progress_cmd))
    bot.add_handler(CommandHandler("plan", plan_cmd))
    bot.add_handler(CommandHandler("check", check_cmd))
    bot.add_handler(CommandHandler("today", today_cmd))
    bot.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_text))
    bot.add_handler(MessageHandler(filters.VOICE, handle_voice))

    print("Bot is running...")
    bot.run_polling()


if __name__ == "__main__":
    main()
