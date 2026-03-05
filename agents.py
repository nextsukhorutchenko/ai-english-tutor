import json
from typing import Optional, Type, TypeVar

import ollama
from pydantic import BaseModel, ValidationError

from config import OLLAMA_MODEL
from schemas import IntentDecision


T = TypeVar("T", bound=BaseModel)


def ask_ai(
    prompt: str,
    system: str = "",
    model: Optional[str] = None,
) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    try:
        response = ollama.chat(
            model=model or OLLAMA_MODEL,
            messages=messages,
        )
        return response["message"]["content"]
    except Exception as e:
        return f"LLM request failed: {e}"


def ask_ai_json(
    prompt: str,
    schema: Type[T],
    system: str = "",
    retries: int = 2,
) -> T:
    for _ in range(retries + 1):
        raw = ask_ai(
            prompt=(
                f"{prompt}\n\n"
                "Return valid JSON only. No markdown, no extra text."
            ),
            system=system,
        )

        try:
            data = json.loads(raw)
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
        return ask_ai_json(prompt, IntentDecision)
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
    return ask_ai(prompt)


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
    return ask_ai(prompt)


def conversation_agent(text: str, level: str = "A2") -> str:
    prompt = f"""
You are a friendly speaking partner for an English learner.

Level: {level}
Student message:
{text}

Respond naturally in short paragraphs.
If student has mistakes, correct them politely with 1 short explanation.
"""
    return ask_ai(prompt)


def lesson_planner(message: str) -> str:
    return route_intent(message).route
