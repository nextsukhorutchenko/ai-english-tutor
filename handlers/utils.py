import asyncio
import functools
import re
import time
from collections import defaultdict, deque
from threading import Lock
from typing import Any, Callable

from telegram.helpers import escape_markdown

from config import MAX_INPUT_CHARS, USER_RATE_LIMIT_MAX_REQUESTS, USER_RATE_LIMIT_WINDOW_SECONDS
from logging_utils import get_logger


_LOG = get_logger(__name__)
_RATE_LOCK = Lock()
_RATE_EVENTS: dict[str, deque[float]] = defaultdict(deque)
_OPEN_BRACKET_RE = re.compile(r"(?<!\\)\[")
_CLOSE_BRACKET_RE = re.compile(r"(?<!\\)\]")


async def run_sync(func: Callable[..., Any], *args, **kwargs) -> Any:
    return await asyncio.to_thread(func, *args, **kwargs)


def md_escape(value: Any) -> str:
    escaped = escape_markdown(str(value), version=1)
    escaped = _OPEN_BRACKET_RE.sub(r"\\[", escaped)
    escaped = _CLOSE_BRACKET_RE.sub(r"\\]", escaped)
    return escaped


def sanitize_ai_reply(text: str, fallback: str = "Sorry, I could not process that right now. Please try again.") -> str:
    value = str(text or "").strip()
    if not value:
        return fallback
    if value.lower().startswith("llm request failed"):
        return fallback
    return value


def enforce_input_limit(text: str, max_chars: int = MAX_INPUT_CHARS) -> tuple[str, bool]:
    value = str(text or "")
    if len(value) <= max_chars:
        return value, False
    return value[:max_chars], True


def is_rate_limited(user_id: str) -> bool:
    now = time.monotonic()
    window = max(1, int(USER_RATE_LIMIT_WINDOW_SECONDS))
    limit = max(1, int(USER_RATE_LIMIT_MAX_REQUESTS))
    uid = str(user_id)

    with _RATE_LOCK:
        q = _RATE_EVENTS[uid]
        while q and (now - q[0]) > window:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
        return False


def guard_handler(name: str):
    """Decorator for timing + crash-safe Telegram handler replies."""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update, context, *args, **kwargs):
            started = time.perf_counter()
            try:
                return await func(update, context, *args, **kwargs)
            except Exception:
                _LOG.exception("handler_failed name=%s", name)
                if getattr(update, "message", None):
                    try:
                        await update.message.reply_text("Temporary error. Please try again in a moment.")
                    except Exception:
                        _LOG.exception("handler_fallback_reply_failed name=%s", name)
                return None
            finally:
                latency_ms = int((time.perf_counter() - started) * 1000)
                _LOG.info("handler_latency name=%s latency_ms=%s", name, latency_ms)

        return wrapper

    return decorator
