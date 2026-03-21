import os

from telegram import Update
from telegram.ext import ContextTypes

from graph import app as langgraph_app
from logging_utils import get_logger
from progress import get_progress, get_recent_mistakes
from tts import text_to_speech
from voice import speech_to_text

from .course import handle_text
from .utils import is_rate_limited, run_sync, sanitize_ai_reply


LOG = get_logger(__name__)


async def send_voice_reply(update: Update, text: str):
    try:
        audio_path = f"temp_audio/reply_{update.effective_user.id}.mp3"
        await text_to_speech(text, audio_path)
        with open(audio_path, "rb") as audio_file:
            await update.get_bot().send_voice(chat_id=update.effective_chat.id, voice=audio_file)
    except Exception:
        LOG.exception("send_voice_reply_failed")
        await update.message.reply_text(text)


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_rate_limited(str(update.effective_user.id)):
        await update.message.reply_text("Too many requests. Please wait a few seconds and try again.")
        return

    file_id = update.message.voice.file_id
    new_file = await context.bot.get_file(file_id)
    os.makedirs("temp_audio", exist_ok=True)
    safe_id = "".join(ch for ch in str(file_id) if ch.isalnum() or ch in {"-", "_"})[:96]
    if not safe_id:
        safe_id = str(update.effective_user.id)
    file_path = f"temp_audio/{safe_id}.ogg"
    await new_file.download_to_drive(file_path)

    text = await run_sync(speech_to_text, file_path)
    if not text:
        await update.message.reply_text("I could not transcribe this voice message.")
        return

    await update.message.reply_text(f"I heard: {text}")
    if context.user_data.get("mode") == "talk":
        user_id = update.effective_user.id
        prog = await run_sync(get_progress, user_id)
        state = {
            "text": text,
            "user_id": str(user_id),
            "intent": "talk",
            "level": prog.get("level", "A1"),
            "mistakes_count": await run_sync(get_recent_mistakes, user_id, 7),
        }
        result = await run_sync(langgraph_app.invoke, state)
        answer = sanitize_ai_reply(result.get("answer", ""))
        await update.message.reply_text(answer)
        await send_voice_reply(update, answer)
        return

    await handle_text(update, context, voice_text=text, is_voice=True)
