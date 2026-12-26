"""心晴教研的结构化契约：范围门、教师简报、教案、审稿、长期偏好与会话。"""
from __future__ import annotations
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


class ScopeAssessment(BaseModel):
    allowed: bool
    level: Literal["ok", "guarded", "blocked"]
    flags: list[str] = Field(default_factory=list)
    action: str = "design_with_guardrails"
    reason: str = ""


class LessonBrief(BaseModel):
    topic: str = Field(min_length=2, max_length=80)
    audience: str = Field(min_length=2, max_length=100)
    duration_minutes: int = Field(ge=20, le=120)
    learning_priorities: list[str] = Field(min_length=1, max_length=4)
    preferred_methods: list[str] = Field(min_length=1, max_length=5)
    constraints: list[str] = Field(min_length=1, max_length=6)
    sensitive_considerations: list[str] = Field(min_length=1, max_length=5)


class ToolTrace(BaseModel):
    round: int = Field(ge=1)
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    observation: str
    ok: bool = True
    rationale: str = ""


class Objective(BaseModel):
    text: str = Field(min_length=5, max_length=180)
    level: Literal["理解", "应用", "反思"]
    evidence: str = Field(min_length=4, max_length=160)


class TeachingSegment(BaseModel):
    minutes: int = Field(ge=1, le=35)
    phase: Literal["衔接", "导入", "讲授", "体验", "反思", "评价", "总结"]
    title: str = Field(min_length=2, max_length=60)
    teacher_moves: str = Field(min_length=10, max_length=480)
    student_moves: str = Field(min_length=5, max_length=360)
    materials: list[str] = Field(default_factory=list, max_length=6)
    safety_note: str = Field(min_length=4, max_length=220)


class LessonPlan(BaseModel):
    title: str = Field(min_length=4, max_length=100)
    big_question: str = Field(min_length=5, max_length=120)
    rationale: str = Field(min_length=10, max_length=400)
    objectives: list[Objective] = Field(min_length=2, max_length=4)
    segments: list[TeachingSegment] = Field(min_length=4, max_length=9)
    assessment_prompt: str = Field(min_length=10, max_length=360)
    assessment_criteria: list[str] = Field(min_length=2, max_length=8)
    inclusion_notes: list[str] = Field(min_length=2, max_length=12)
    materials: list[str] = Field(min_length=1, max_length=12)
    closing_invitation: str = Field(min_length=5, max_length=200)

    @field_validator("segments")
    @classmethod
    def nonempty_segments(cls, value: list[TeachingSegment]) -> list[TeachingSegment]:
        if not value:
            raise ValueError("需要教学环节")
        return value


class ReviewResult(BaseModel):
    approved: bool
    alignment_score: int = Field(ge=1, le=5)
    safety_score: int = Field(ge=1, le=5)
    feasibility_score: int = Field(ge=1, le=5)
    assessment_score: int = Field(ge=1, le=5)
    concerns: list[str] = Field(default_factory=list)
    required_changes: list[str] = Field(default_factory=list)


class LessonSummary(BaseModel):
    session_id: str
    timestamp: str
    topic: str
    title: str
    duration_minutes: int
    objectives: list[str] = Field(default_factory=list)
    activity_titles: list[str] = Field(default_factory=list)


class TeacherMemory(BaseModel):
    teacher_id: str
    display_name: str
    consent: bool
    consent_at: str = Field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    created_at: str = Field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    updated_at: str = Field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    preferences: list[str] = Field(default_factory=list)
    summaries: list[LessonSummary] = Field(default_factory=list)
    active_plan: LessonPlan | None = None
    interaction_count: int = 0


class SessionRecord(BaseModel):
    session_id: str
    teacher_id: str
    timestamp: str = Field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    mode: Literal["normal", "blocked_scope", "human_review_fallback"] = "normal"
    message_excerpt: str = ""
    scope: ScopeAssessment
    brief: LessonBrief | None = None
    tool_trace: list[ToolTrace] = Field(default_factory=list)
    plan: LessonPlan | None = None
    review: ReviewResult | None = None
    revision_count: int = 0
    approved: bool = True
    memory_updated: bool = False
    final_response: str = ""
    elapsed_seconds: float = 0.0
