from typing import Iterable

from agents import ask_ai_json
from schemas import WeeklyPlan


def _format_plan(plan: WeeklyPlan) -> str:
    lines = ["Weekly Plan", f"Why this plan: {plan.rationale}", ""]
    for item in plan.items:
        lines.append(f"{item.day} | {item.focus} ({item.est_minutes} min)")
        for task in item.tasks:
            lines.append(f"- {task}")
        lines.append("")
    return "\n".join(lines).strip()


def generate_plan(level: str, mistakes_count: int, weak_objectives: Iterable[str] | None = None) -> str:
    weak_list = ", ".join(list(weak_objectives or [])[:5]) or "no specific weak objective yet"
    prompt = f"""
Create a 7-day English learning plan.

Student level: {level}
Recent mistakes count: {mistakes_count}
Weak objectives: {weak_list}

Rules:
- Each day must have 2-4 tasks.
- Include listening, speaking, grammar, and vocabulary across the week.
- Keep tasks short and practical.

Return JSON with:
- rationale
- items: array of 7 objects with fields day, focus, est_minutes, tasks.
"""
    try:
        plan = ask_ai_json(
            prompt,
            WeeklyPlan,
            task_type="plan",
            prefer_cloud=True,
        )
        return _format_plan(plan)
    except ValueError:
        return (
            "Weekly Plan\n"
            "Why this plan: fallback plan because structured generation failed.\n\n"
            "Mon | Vocabulary + review (20 min)\n"
            "- Learn 10 words in context\n"
            "- Review due words\n\n"
            "Tue | Grammar (20 min)\n"
            "- Do 3 grammar exercises\n"
            "- Speak 5 example sentences\n"
        )
