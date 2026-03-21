from typing import List, Literal

from pydantic import BaseModel, Field


class IntentDecision(BaseModel):
    route: Literal["vocab", "grammar", "talk", "check", "plan"] = "talk"
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    reason: str = "default route"


class AssessmentResult(BaseModel):
    correct: bool
    score: int = Field(default=0, ge=0, le=100)
    feedback: str = "Try again."
    accepted_answer: str = ""
    correction: str = ""
    error_type: str = "none"


class ErrorAnalysisResult(BaseModel):
    mistake: bool = True
    error_type: str = "grammar"
    explanation: str = ""
    correct_sentence: str = ""
    tips: List[str] = Field(default_factory=list)


class WeeklyPlanItem(BaseModel):
    day: str
    focus: str
    est_minutes: int = Field(default=20, ge=5, le=120)
    tasks: List[str]


class WeeklyPlan(BaseModel):
    rationale: str
    items: List[WeeklyPlanItem]


class IsQuestion(BaseModel):
    is_question: bool
