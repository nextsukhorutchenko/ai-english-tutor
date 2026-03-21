import os

from telegram import Update
from telegram.ext import ContextTypes

from graph import app as langgraph_app
from logging_utils import get_logger
from progress import get_progress, learn_word
from rag_memory import save_word
from repetition import get_due_words, schedule
from tts import text_to_speech
from vocab_data import UNITS, get_unit_names
from vocab_engine import (
    end_session,
    get_confused_pairs,
    get_daily_vocab_stats,
    get_mistake_notebook,
    get_skill_graph,
    get_weak_words,
    skip_step,
    start_session,
    start_single_word_session,
    submit_answer,
)

from .utils import enforce_input_limit, is_rate_limited, md_escape, run_sync, sanitize_ai_reply


LOG = get_logger(__name__)


async def _send_pronunciation_audio(update: Update, word: str):
    text = str(word or "").strip()
    if not text:
        return

    safe = "".join(ch for ch in text.lower() if ch.isalnum())[:40] or "word"
    audio_path = f"temp_audio/pron_{update.effective_user.id}_{safe}.mp3"
    try:
        os.makedirs("temp_audio", exist_ok=True)
        await text_to_speech(text, audio_path)
        with open(audio_path, "rb") as audio_file:
            await update.get_bot().send_voice(chat_id=update.effective_chat.id, voice=audio_file)
    except Exception:
        LOG.exception("send_pronunciation_audio_failed word=%s", text)


async def _maybe_send_intro_pronunciation(update: Update, result: dict):
    if result.get("step") != "intro":
        return
    await _send_pronunciation_audio(update, result.get("pronunciation_text") or result.get("word"))


async def vocab_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if is_rate_limited(str(user_id)):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return

    if not context.args:
        await update.message.reply_text("Usage: /vocab <word>")
        return

    word = " ".join(context.args).strip()
    word, _ = enforce_input_limit(word, max_chars=120)
    prog = await run_sync(get_progress, user_id)
    await update.message.reply_text(f"Generating lesson for '{word}'...")

    result = await run_sync(
        langgraph_app.invoke,
        {"text": word, "user_id": str(user_id), "intent": "vocab", "level": prog.get("level", "A1")},
    )
    answer = sanitize_ai_reply(result.get("answer"), "Could not generate vocabulary explanation.")
    translation_hint = answer.splitlines()[0][:180] if answer else ""

    context.user_data["mode"] = "vocab"
    session_res = await run_sync(
        start_single_word_session,
        str(user_id),
        word,
        definition=translation_hint,
        example=f"I want to learn {word}.",
        translation=translation_hint,
    )

    if "error" in session_res:
        await update.message.reply_text(session_res["error"])
        context.user_data["mode"] = "course"
        return

    # Persist learning only after successful session creation.
    await run_sync(save_word, str(user_id), word, translation_hint)
    await run_sync(schedule, str(user_id), word)
    await run_sync(learn_word, user_id)
    await update.message.reply_text("Here is your lesson:\n\n" + session_res["message"])
    await _maybe_send_intro_pronunciation(update, session_res)


async def learn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    if is_rate_limited(user_id):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return

    if not context.args:
        units = get_unit_names()
        await update.message.reply_text(f"Usage: /learn <unit>\n\nAvailable units: {', '.join(units)}")
        return

    unit_name = context.args[0].lower()
    context.user_data["mode"] = "vocab"
    result = await run_sync(start_session, user_id, unit_name)

    if "error" in result:
        await update.message.reply_text(result["error"])
        return

    await update.message.reply_text(result["message"])
    await _maybe_send_intro_pronunciation(update, result)


async def units_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = ["📚 *Available Vocabulary Units*\n"]
    for unit_item in UNITS:
        word_count = len(unit_item["words"])
        lines.append(
            f"• *{md_escape(unit_item['unit'])}* ({md_escape(unit_item['level'])}) — {word_count} words"
        )
    lines.append("\nUse /learn <unit> to start!")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def skills_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    unit_name = context.args[0].lower() if context.args else None

    if not unit_name:
        all_units = get_unit_names()
        lines = ["📊 *Skill Graph*\n"]
        for uname in all_units:
            skills = await run_sync(get_skill_graph, user_id, uname)
            if skills:
                avg = sum(skills.values()) / len(skills)
                icon = "🟢" if avg >= 0.7 else "🟡" if avg >= 0.4 else "🔴"
                lines.append(f"{icon} *{md_escape(uname)}*: {avg:.0%} ({len(skills)} words)")
        if len(lines) == 1:
            lines.append("No skills tracked yet. Use /learn <unit> to start!")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
        return

    skills = await run_sync(get_skill_graph, user_id, unit_name)
    if not skills:
        await update.message.reply_text(f"No skills for unit '{unit_name}' yet.")
        return

    lines = [f"📊 *Skill Graph — {md_escape(unit_name)}*\n"]
    for word, score in sorted(skills.items(), key=lambda x: -x[1]):
        icon = "🟢" if score >= 0.7 else "🟡" if score >= 0.4 else "🔴"
        bar = "█" * int(score * 10) + "░" * (10 - int(score * 10))
        lines.append(f"{icon} {md_escape(word)}: {bar} {score:.0%}")

    weak = await run_sync(get_weak_words, user_id, unit_name, 3)
    if weak:
        lines.append("\n🔄 *Focus on:* " + ", ".join(md_escape(w["word"]) for w in weak))
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def mistakes_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    mistakes = await run_sync(get_mistake_notebook, user_id, 15)
    if not mistakes:
        await update.message.reply_text("📓 Your mistake notebook is empty. Great job!")
        return

    lines = ["📓 *Mistake Notebook*\n"]
    for mistake in mistakes:
        lines.append(
            f"• *{md_escape(mistake['word'])}* ({md_escape(mistake['unit'])}): "
            f"_{md_escape(mistake['user_answer'])}_ → _{md_escape(mistake['expected_answer'])}_"
        )

    pairs = await run_sync(get_confused_pairs, user_id)
    if pairs:
        lines.append("\n⚠️ *You often confuse:*")
        for pair in pairs[:5]:
            lines.append(f"  • {md_escape(pair)}")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def mission_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    stats = await run_sync(get_daily_vocab_stats, user_id)
    due = len(await run_sync(get_due_words, user_id))

    words_goal = 5
    mistakes_goal = 3
    words_done = min(stats["words_practiced"], words_goal)
    mistakes_fixed = min(stats["mistakes_today"], mistakes_goal)

    def bar(done, total):
        filled = int(done / total * 5) if total else 0
        return "▓" * filled + "░" * (5 - filled)

    msg = (
        "🎯 *Daily Mission*\n\n"
        f"📝 Learn words: {bar(words_done, words_goal)} {words_done}/{words_goal}\n"
        f"🔧 Fix mistakes: {bar(mistakes_fixed, mistakes_goal)} {mistakes_fixed}/{mistakes_goal}\n"
        f"📖 SRS reviews due: {due}\n\n"
        "Use /learn <unit> to continue!"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def handle_vocab_session_message(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    if context.user_data.get("mode", "course") != "vocab":
        return False

    user_id = str(update.effective_user.id)
    if is_rate_limited(user_id):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return True

    text, was_trimmed = enforce_input_limit(text)
    if was_trimmed:
        await update.message.reply_text("Message trimmed to keep response fast.")

    lowered = text.lower().strip()
    if lowered in {"stop", "quit", "exit", "/stop"}:
        await run_sync(end_session, user_id)
        context.user_data["mode"] = "course"
        await update.message.reply_text("Vocab session ended. Use /learn <unit> to start again.")
        return True

    if lowered in {"skip", "/skip"}:
        result = await run_sync(skip_step, user_id)
        if "error" in result:
            await update.message.reply_text(result["error"])
            return True
        msg = result.get("message", "")
        if msg:
            await update.message.reply_text(msg)
        await _maybe_send_intro_pronunciation(update, result)
        if result.get("step") == "complete":
            context.user_data["mode"] = "course"
        return True

    result = await run_sync(submit_answer, user_id, text)
    if "error" in result:
        await update.message.reply_text(result["error"])
        context.user_data["mode"] = "course"
        return True

    feedback = result.get("feedback", "")
    if feedback:
        await update.message.reply_text(feedback)

    msg = result.get("message", "")
    if msg:
        await update.message.reply_text(msg)
    await _maybe_send_intro_pronunciation(update, result)

    if result.get("step") == "complete":
        context.user_data["mode"] = "course"
    return True





