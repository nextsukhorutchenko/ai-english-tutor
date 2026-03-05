import os


def _to_int(value: str, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3:8b").strip()
COURSE_SPREADSHEET_NAME = os.getenv("COURSE_SPREADSHEET_NAME", "English Courses").strip()
COURSE_CACHE_TTL_SECONDS = _to_int(os.getenv("COURSE_CACHE_TTL_SECONDS", "300"), 300)
TUTOR_DB_PATH = os.getenv("TUTOR_DB_PATH", "tutor.db").strip()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small").strip()
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu").strip()
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()
