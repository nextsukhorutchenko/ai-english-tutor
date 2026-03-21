import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _to_int(value: str, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value: str, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
COURSE_SPREADSHEET_NAME = os.getenv("COURSE_SPREADSHEET_NAME", "English Courses").strip()
COURSE_CACHE_TTL_SECONDS = _to_int(os.getenv("COURSE_CACHE_TTL_SECONDS", "300"), 300)
TUTOR_DB_PATH = os.getenv("TUTOR_DB_PATH", "tutor.db").strip()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small").strip()
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu").strip()
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8").strip()

OLLAMA_TIMEOUT_SECONDS = _to_float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "45"), 45.0)
OLLAMA_MAX_RETRIES = _to_int(os.getenv("OLLAMA_MAX_RETRIES", "2"), 2)
OLLAMA_RETRY_BACKOFF_SECONDS = _to_float(os.getenv("OLLAMA_RETRY_BACKOFF_SECONDS", "0.8"), 0.8)
OLLAMA_THREAD_POOL_WORKERS = _to_int(os.getenv("OLLAMA_THREAD_POOL_WORKERS", "4"), 4)

_LEGACY_OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "").strip()
if _LEGACY_OLLAMA_MODEL:
    if "cloud" in _LEGACY_OLLAMA_MODEL.lower():
        OLLAMA_LOCAL_MODEL = os.getenv("OLLAMA_LOCAL_MODEL", "qwen2.5:7b").strip()
        OLLAMA_CLOUD_MODEL = os.getenv("OLLAMA_CLOUD_MODEL", _LEGACY_OLLAMA_MODEL).strip()
    else:
        OLLAMA_LOCAL_MODEL = os.getenv("OLLAMA_LOCAL_MODEL", _LEGACY_OLLAMA_MODEL).strip()
        OLLAMA_CLOUD_MODEL = os.getenv("OLLAMA_CLOUD_MODEL", "kimi-k2.5:cloud").strip()
else:
    OLLAMA_LOCAL_MODEL = os.getenv("OLLAMA_LOCAL_MODEL", "qwen2.5:7b").strip()
    OLLAMA_CLOUD_MODEL = os.getenv("OLLAMA_CLOUD_MODEL", "kimi-k2.5:cloud").strip()

# Backward compatibility alias used by older modules/tests.
OLLAMA_MODEL = OLLAMA_LOCAL_MODEL

LLM_CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "1").strip() not in {"0", "false", "False"}
LLM_CACHE_TTL_SECONDS = _to_int(os.getenv("LLM_CACHE_TTL_SECONDS", "1800"), 1800)
LLM_CACHE_MAX_SIZE = _to_int(os.getenv("LLM_CACHE_MAX_SIZE", "512"), 512)
LLM_PROMPT_MAX_CHARS = _to_int(os.getenv("LLM_PROMPT_MAX_CHARS", "6000"), 6000)
LLM_COMPLEX_PROMPT_THRESHOLD = _to_int(os.getenv("LLM_COMPLEX_PROMPT_THRESHOLD", "1000"), 1000)

MAX_INPUT_CHARS = _to_int(os.getenv("MAX_INPUT_CHARS", "1200"), 1200)
MAX_LLM_INPUT_CHARS = _to_int(os.getenv("MAX_LLM_INPUT_CHARS", "900"), 900)
USER_RATE_LIMIT_WINDOW_SECONDS = _to_int(os.getenv("USER_RATE_LIMIT_WINDOW_SECONDS", "10"), 10)
USER_RATE_LIMIT_MAX_REQUESTS = _to_int(os.getenv("USER_RATE_LIMIT_MAX_REQUESTS", "8"), 8)
