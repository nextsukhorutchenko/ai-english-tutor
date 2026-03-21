import hashlib
import json
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Any, Optional, Type, TypeVar

import ollama
from pydantic import BaseModel, ValidationError

from config import (
    LLM_CACHE_ENABLED,
    LLM_CACHE_MAX_SIZE,
    LLM_CACHE_TTL_SECONDS,
    LLM_COMPLEX_PROMPT_THRESHOLD,
    LLM_PROMPT_MAX_CHARS,
    OLLAMA_CLOUD_MODEL,
    OLLAMA_LOCAL_MODEL,
    OLLAMA_MAX_RETRIES,
    OLLAMA_RETRY_BACKOFF_SECONDS,
    OLLAMA_THREAD_POOL_WORKERS,
    OLLAMA_TIMEOUT_SECONDS,
)
from logging_utils import get_logger
from schemas import IntentDecision


T = TypeVar("T", bound=BaseModel)
_THINK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NL_RE = re.compile(r"\n{3,}")
_OLLAMA_POOL = ThreadPoolExecutor(max_workers=max(1, OLLAMA_THREAD_POOL_WORKERS), thread_name_prefix="ollama-chat")
_LOG = get_logger(__name__)
_CACHE_LOCK = threading.Lock()
_CACHE: OrderedDict[str, tuple[float, str]] = OrderedDict()

_LOCAL_TASK_TYPES = {
    "deterministic",
    "vocabulary",
    "intent",
    "question_classifier",
    "short_explanation",
    "quick_check",
    "rag_short",
}
_CLOUD_TASK_TYPES = {
    "grammar_reasoning",
    "ambiguous_grading",
    "conversation",
    "long_form",
    "plan",
    "error_analysis",
}


def _is_cloud_model(model: str) -> bool:
    return "cloud" in (model or "").lower()


def _compress_text(text: str, max_chars: int) -> str:
    value = str(text or "").strip()
    if not value:
        return ""

    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in value.splitlines()]
    compact = "\n".join(line for line in lines if line)
    compact = _MULTI_NL_RE.sub("\n\n", compact).strip()
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 24].rstrip() + "\n[truncated for safety]"


def _parse_json_content(raw: str) -> Any:
    cleaned = _THINK_RE.sub("", (raw or "")).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    fenced = _JSON_FENCE_RE.search(cleaned)
    if fenced:
        try:
            return json.loads(fenced.group(1).strip())
        except json.JSONDecodeError:
            pass

    for open_char, close_char in (("{", "}"), ("[", "]")):
        start = cleaned.find(open_char)
        end = cleaned.rfind(close_char)
        if start == -1 or end == -1 or end <= start:
            continue
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError:
            continue

    raise json.JSONDecodeError("No valid JSON object found", cleaned, 0)


def _route_model(task_type: str, prompt: str, prefer_cloud: Optional[bool]) -> str:
    if prefer_cloud is True:
        return OLLAMA_CLOUD_MODEL
    if prefer_cloud is False:
        return OLLAMA_LOCAL_MODEL

    task = str(task_type or "general").strip().lower()
    if task in _LOCAL_TASK_TYPES:
        return OLLAMA_LOCAL_MODEL
    if task in _CLOUD_TASK_TYPES:
        return OLLAMA_CLOUD_MODEL
    if len(prompt) >= LLM_COMPLEX_PROMPT_THRESHOLD:
        return OLLAMA_CLOUD_MODEL
    return OLLAMA_LOCAL_MODEL


def _get_cache(key: str) -> Optional[str]:
    if not LLM_CACHE_ENABLED:
        return None
    now = time.time()
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if not item:
            return None
        expires_at, value = item
        if expires_at <= now:
            _CACHE.pop(key, None)
            return None
        _CACHE.move_to_end(key)
        return value


def _set_cache(key: str, value: str) -> None:
    if not LLM_CACHE_ENABLED:
        return
    with _CACHE_LOCK:
        _CACHE[key] = (time.time() + max(1, LLM_CACHE_TTL_SECONDS), value)
        _CACHE.move_to_end(key)
        while len(_CACHE) > max(16, LLM_CACHE_MAX_SIZE):
            _CACHE.popitem(last=False)


def _extract_usage(response: dict) -> tuple[Optional[int], Optional[int]]:
    prompt_tokens = response.get("prompt_eval_count")
    completion_tokens = response.get("eval_count")
    if prompt_tokens is None:
        prompt_tokens = response.get("prompt_tokens")
    if completion_tokens is None:
        completion_tokens = response.get("completion_tokens")
    return prompt_tokens, completion_tokens


def _build_cache_key(model: str, task_type: str, response_format: Optional[str], system: str, prompt: str) -> str:
    payload = f"{model}|{task_type}|{response_format or ''}|{system}|{prompt}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def ask_ai(
    prompt: str,
    system: str = "",
    model: Optional[str] = None,
    response_format: Optional[str] = None,
    task_type: str = "general",
    prefer_cloud: Optional[bool] = None,
    use_cache: bool = True,
) -> str:
    prompt_compact = _compress_text(prompt, LLM_PROMPT_MAX_CHARS)
    system_compact = _compress_text(system, max(800, LLM_PROMPT_MAX_CHARS // 3))

    selected_model = model or _route_model(task_type, prompt_compact, prefer_cloud)
    models_to_try = [selected_model]

    # Required fallback: cloud -> local
    if _is_cloud_model(selected_model) and OLLAMA_LOCAL_MODEL and OLLAMA_LOCAL_MODEL != selected_model:
        models_to_try.append(OLLAMA_LOCAL_MODEL)

    max_attempts = max(1, int(OLLAMA_MAX_RETRIES) + 1)
    last_error = "temporary backend error"

    for candidate_model in models_to_try:
        cache_key = _build_cache_key(candidate_model, task_type, response_format, system_compact, prompt_compact)
        if use_cache:
            cached = _get_cache(cache_key)
            if cached is not None:
                _LOG.info(
                    "llm_call cache_hit=1 task_type=%s model=%s prompt_chars=%s",
                    task_type,
                    candidate_model,
                    len(prompt_compact),
                )
                return cached

        kwargs = {
            "model": candidate_model,
            "messages": [],
        }
        if system_compact:
            kwargs["messages"].append({"role": "system", "content": system_compact})
        kwargs["messages"].append({"role": "user", "content": prompt_compact})
        if response_format:
            kwargs["format"] = response_format

        for attempt in range(max_attempts):
            started = time.perf_counter()
            try:
                future = _OLLAMA_POOL.submit(ollama.chat, **kwargs)
                response = future.result(timeout=max(1.0, float(OLLAMA_TIMEOUT_SECONDS)))
                latency_ms = int((time.perf_counter() - started) * 1000)
                content = response.get("message", {}).get("content", "")

                prompt_tokens, completion_tokens = _extract_usage(response)
                _LOG.info(
                    "llm_call cache_hit=0 task_type=%s model=%s latency_ms=%s prompt_chars=%s completion_chars=%s prompt_tokens=%s completion_tokens=%s",
                    task_type,
                    candidate_model,
                    latency_ms,
                    len(prompt_compact),
                    len(content),
                    prompt_tokens if _is_cloud_model(candidate_model) else "-",
                    completion_tokens if _is_cloud_model(candidate_model) else "-",
                )

                if use_cache and content:
                    _set_cache(cache_key, content)
                return content

            except TypeError as e:
                # Older ollama clients may not support "format".
                if "format" in kwargs:
                    kwargs.pop("format", None)
                    last_error = "client format unsupported"
                    continue
                last_error = f"type error: {e}"
                _LOG.warning("ollama_type_error task_type=%s model=%s error=%s", task_type, candidate_model, e)
            except FuturesTimeoutError:
                last_error = f"request timed out after {OLLAMA_TIMEOUT_SECONDS}s"
                _LOG.warning(
                    "ollama_timeout task_type=%s model=%s attempt=%s timeout_s=%s",
                    task_type,
                    candidate_model,
                    attempt + 1,
                    OLLAMA_TIMEOUT_SECONDS,
                )
            except Exception as e:
                last_error = "backend request failed"
                _LOG.warning(
                    "ollama_error task_type=%s model=%s attempt=%s error=%s",
                    task_type,
                    candidate_model,
                    attempt + 1,
                    e,
                )

            if attempt < max_attempts - 1:
                backoff = max(0.0, float(OLLAMA_RETRY_BACKOFF_SECONDS)) * (2**attempt)
                if backoff:
                    time.sleep(backoff)

        if candidate_model != models_to_try[-1]:
            _LOG.warning("llm_fallback from_model=%s to_model=%s task_type=%s", candidate_model, models_to_try[-1], task_type)

    return f"LLM request failed: {last_error}"


def ask_ai_json(
    prompt: str,
    schema: Type[T],
    system: str = "",
    retries: int = 2,
    task_type: str = "general",
    prefer_cloud: Optional[bool] = None,
) -> T:
    for _ in range(retries + 1):
        raw = ask_ai(
            prompt=(
                f"{prompt}\n\n"
                "Return valid JSON only. No markdown, no extra text."
            ),
            system=(
                f"{system}\n\n"
                "You are a strict JSON API. Return only valid JSON that matches the schema."
            ).strip(),
            response_format="json",
            task_type=task_type,
            prefer_cloud=prefer_cloud,
        )

        try:
            data = _parse_json_content(raw)
            return schema.model_validate(data)
        except (json.JSONDecodeError, ValidationError):
            continue

    raise ValueError(f"Failed to parse JSON for schema {schema.__name__}")


def route_intent(message: str) -> IntentDecision:
    lowered = message.lower().strip()

    if lowered.startswith("/vocab") or lowered.startswith("vocab "):
        return IntentDecision(route="vocab", confidence=0.98, reason="direct vocab command")
    if lowered.startswith("/grammar") or "grammar" in lowered:
        return IntentDecision(route="grammar", confidence=0.9, reason="grammar keyword")
    if lowered.startswith("/check"):
        return IntentDecision(route="check", confidence=0.99, reason="direct check command")
    if lowered.startswith("/plan"):
        return IntentDecision(route="plan", confidence=0.99, reason="direct plan command")
    if lowered.startswith("/talk"):
        return IntentDecision(route="talk", confidence=0.99, reason="direct talk command")

    prompt = f"""
You are an intent router for an English tutor.

Message:
{message}

Choose route from: vocab, grammar, talk, check, plan.
Return JSON with:
- route
- confidence (0..1)
- reason
"""
    try:
        return ask_ai_json(prompt, IntentDecision, task_type="intent", prefer_cloud=False)
    except ValueError:
        return IntentDecision(route="talk", confidence=0.5, reason="fallback")


def vocabulary_agent(word: str, native_lang: str = "Ukrainian") -> str:
    prompt = f"""
You are an English teacher.

Teach word: {word}
Native language: {native_lang}

Give:
1) translation,
2) CEFR level hint,
3) 2 examples,
4) one short question to the student.

Keep output concise and beginner-friendly.
"""
    return ask_ai(prompt, task_type="vocabulary", prefer_cloud=False)


def grammar_agent(level: str = "A2", focus: str = "") -> str:
    focus_text = f"Focus: {focus}" if focus else "Focus: most important current weakness."
    prompt = f"""
Create 3 English grammar exercises.
Level: {level}
{focus_text}

Each exercise must include:
- task
- answer
- one-line explanation

Keep it practical.
"""
    return ask_ai(prompt, task_type="grammar_reasoning", prefer_cloud=True)


def conversation_agent(text: str, level: str = "A2") -> str:
    prompt = f"""
You are a friendly speaking partner for an English learner.

Level: {level}
Student message:
{text}

Respond naturally in short paragraphs.
If student has mistakes, correct them politely with 1 short explanation.
"""
    return ask_ai(prompt, task_type="conversation", prefer_cloud=True)


def lesson_planner(message: str) -> str:
    return route_intent(message).route
