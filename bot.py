from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters

from config import TELEGRAM_BOT_TOKEN
from handlers.course import (
    check_cmd,
    continue_cmd,
    courses_cmd,
    grade_cmd,
    grammar_cmd,
    handle_text,
    plan_cmd,
    progress_cmd,
    restart_cmd,
    review_cmd,
    start_cmd,
    start_course_cmd,
    talk_cmd,
    today_cmd,
)
from handlers.speech import handle_voice
from handlers.utils import guard_handler
from handlers.vocab import learn_cmd, mission_cmd, mistakes_cmd, skills_cmd, units_cmd, vocab_cmd
from logging_utils import get_logger, setup_logging


LOG = get_logger(__name__)


async def _error_handler(update, context):
    LOG.exception("telegram_update_failed error=%s", getattr(context, "error", None))
    if update and getattr(update, "effective_message", None):
        try:
            await update.effective_message.reply_text("Temporary server issue. Please try again.")
        except Exception:
            LOG.exception("telegram_error_fallback_failed")


def main():
    setup_logging()

    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN environment variable.")

    bot = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()

    bot.add_handler(CommandHandler("start", guard_handler("start_cmd")(start_cmd)))
    bot.add_handler(CommandHandler("courses", guard_handler("courses_cmd")(courses_cmd)))
    bot.add_handler(CommandHandler("start_course", guard_handler("start_course_cmd")(start_course_cmd)))
    bot.add_handler(CommandHandler("continue", guard_handler("continue_cmd")(continue_cmd)))
    bot.add_handler(CommandHandler("restart", guard_handler("restart_cmd")(restart_cmd)))
    bot.add_handler(CommandHandler("vocab", guard_handler("vocab_cmd")(vocab_cmd)))
    bot.add_handler(CommandHandler("grammar", guard_handler("grammar_cmd")(grammar_cmd)))
    bot.add_handler(CommandHandler("talk", guard_handler("talk_cmd")(talk_cmd)))
    bot.add_handler(CommandHandler("review", guard_handler("review_cmd")(review_cmd)))
    bot.add_handler(CommandHandler("grade", guard_handler("grade_cmd")(grade_cmd)))
    bot.add_handler(CommandHandler("progress", guard_handler("progress_cmd")(progress_cmd)))
    bot.add_handler(CommandHandler("plan", guard_handler("plan_cmd")(plan_cmd)))
    bot.add_handler(CommandHandler("check", guard_handler("check_cmd")(check_cmd)))
    bot.add_handler(CommandHandler("today", guard_handler("today_cmd")(today_cmd)))
    bot.add_handler(CommandHandler("learn", guard_handler("learn_cmd")(learn_cmd)))
    bot.add_handler(CommandHandler("units", guard_handler("units_cmd")(units_cmd)))
    bot.add_handler(CommandHandler("skills", guard_handler("skills_cmd")(skills_cmd)))
    bot.add_handler(CommandHandler("mistakes", guard_handler("mistakes_cmd")(mistakes_cmd)))
    bot.add_handler(CommandHandler("mission", guard_handler("mission_cmd")(mission_cmd)))
    bot.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), guard_handler("handle_text")(handle_text)))
    bot.add_handler(MessageHandler(filters.VOICE, guard_handler("handle_voice")(handle_voice)))
    bot.add_error_handler(_error_handler)

    LOG.info("bot_starting")
    bot.run_polling()


if __name__ == "__main__":
    main()
