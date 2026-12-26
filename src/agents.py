"""需求分析、ReAct资源检索、教学设计、独立审稿四个角色。"""
from __future__ import annotations
import json
from typing import Callable
from pydantic import ValidationError
from .errors import AgentOutputError, LLMError, ToolError
from .llm_client import LLMClient
from .models import LessonBrief, LessonPlan, ReviewResult, ScopeAssessment, ToolTrace
from .prompt_manager import PromptManager
from .tools import ToolRegistry


class BriefAgent:
    def __init__(self, llm: LLMClient, pm: PromptManager) -> None:
        self.llm, self.pm = llm, pm

    def run(self, message: str, memory_context: dict, scope: ScopeAssessment) -> LessonBrief:
        prompt = self.pm.render("brief.j2", message=message, memory_json=memory_context, scope_json=scope.model_dump())
        try:
            return LessonBrief.model_validate(self.llm.chat_json([{"role": "user", "content": prompt}], temperature=0.1, max_tokens=1400))
        except ValidationError as exc:
            raise AgentOutputError(f"教学简报校验失败：{exc.errors()[0].get('msg')}") from exc
        except Exception as exc:
            if isinstance(exc, (AgentOutputError, LLMError)): raise
            raise AgentOutputError(f"Brief 失败：{type(exc).__name__}") from exc


class ToolAgent:
    def __init__(self, llm: LLMClient, pm: PromptManager, registry: ToolRegistry, max_rounds: int = 3) -> None:
        self.llm, self.pm, self.registry, self.max_rounds = llm, pm, registry, max_rounds

    def run(self, brief: LessonBrief, scope: ScopeAssessment, output_fn: Callable[[str], None] = print) -> list[ToolTrace]:
        messages = [
            {"role": "system", "content": self.pm.render("react_system.j2", brief_json=brief.model_dump(), scope_json=scope.model_dump())},
            {"role": "user", "content": f"请检索与“{brief.topic}”匹配的大纲、活动模板、评价模板和边界指南。"},
        ]
        traces: list[ToolTrace] = []
        for round_no in range(1, self.max_rounds + 1):
            reply = self.llm.chat_with_tools(messages, self.registry.openai_tools(), temperature=0.1, max_tokens=900)
            if not reply.tool_calls:
                if not traces:
                    messages.append({"role": "user", "content": "你还没有调用工具。请现在调用合适的本地课程工具，不要直接结束。"})
                    continue
                break
            messages.append(reply.assistant_message)
            for call in reply.tool_calls:
                args = {}; ok = True
                try:
                    args = json.loads(call.arguments or "{}")
                    result = self.registry.execute(call.name, args)
                    observation = json.dumps(result, ensure_ascii=False)
                except (json.JSONDecodeError, ToolError) as exc:
                    result = {"ok": False, "error": str(exc)}
                    observation = json.dumps(result, ensure_ascii=False); ok = False
                trace = ToolTrace(round=round_no, tool=call.name, arguments=args if isinstance(args, dict) else {}, observation=observation[:5000], ok=ok, rationale=(reply.text or "").strip()[:240])
                traces.append(trace)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": observation[:6500]})
                output_fn(f"  [ReAct 第{round_no}轮] {call.name}({json.dumps(args, ensure_ascii=False)}) → ok={ok}，观察={observation[:115]}…")
        if not traces:
            raise AgentOutputError("ReAct 资源检索循环未产生真实工具调用。")
        return traces


def _observations(traces: list[ToolTrace]) -> list[dict]:
    out = []
    for t in traces:
        if t.ok:
            try: out.append({"tool": t.tool, "arguments": t.arguments, "result": json.loads(t.observation)})
            except json.JSONDecodeError: pass
    return out


def validate_plan(plan: LessonPlan, brief: LessonBrief) -> None:
    total = sum(s.minutes for s in plan.segments)
    if total != brief.duration_minutes:
        raise AgentOutputError(f"教案时长校验失败：环节合计{total}分钟，教师要求{brief.duration_minutes}分钟")
    if not any(s.phase == "体验" for s in plan.segments):
        raise AgentOutputError("教案缺少体验活动环节")
    if not any("不" in n or "自愿" in n or "匿名" in n or "可选择" in n for n in plan.inclusion_notes):
        raise AgentOutputError("教案缺少自愿/不强制自我暴露的包容性说明")


class DesignerAgent:
    def __init__(self, llm: LLMClient, pm: PromptManager) -> None:
        self.llm, self.pm = llm, pm

    def run(self, message: str, brief: LessonBrief, memory_context: dict, scope: ScopeAssessment, traces: list[ToolTrace]) -> LessonPlan:
        prompt = self.pm.render("designer.j2", message=message, brief_json=brief.model_dump(), memory_json=memory_context, scope_json=scope.model_dump(), observations_json=_observations(traces))
        try:
            plan = LessonPlan.model_validate(self.llm.chat_json([{"role": "user", "content": prompt}], temperature=0.3, max_tokens=3800))
            validate_plan(plan, brief)
            return plan
        except ValidationError as exc:
            raise AgentOutputError(f"教案JSON校验失败：{exc.errors()[0].get('msg')}") from exc
        except Exception as exc:
            if isinstance(exc, (AgentOutputError, LLMError)): raise
            raise AgentOutputError(f"Designer 失败：{type(exc).__name__}") from exc

    def revise(self, message: str, brief: LessonBrief, scope: ScopeAssessment, traces: list[ToolTrace], plan: LessonPlan, review: ReviewResult) -> LessonPlan:
        prompt = self.pm.render("revise.j2", message=message, brief_json=brief.model_dump(), scope_json=scope.model_dump(), observations_json=_observations(traces), plan_json=plan.model_dump(), concerns=review.concerns, required_changes=review.required_changes)
        try:
            revised = LessonPlan.model_validate(self.llm.chat_json([{"role": "user", "content": prompt}], temperature=0.25, max_tokens=3800))
            validate_plan(revised, brief)
            return revised
        except ValidationError as exc:
            raise AgentOutputError(f"修订教案JSON校验失败：{exc.errors()[0].get('msg')}") from exc
        except Exception as exc:
            if isinstance(exc, (AgentOutputError, LLMError)): raise
            raise AgentOutputError(f"修订 Designer 失败：{type(exc).__name__}") from exc


class ReviewerAgent:
    def __init__(self, llm: LLMClient, pm: PromptManager) -> None:
        self.llm, self.pm = llm, pm

    def run(self, message: str, brief: LessonBrief, scope: ScopeAssessment, traces: list[ToolTrace], plan: LessonPlan) -> ReviewResult:
        prompt = self.pm.render("reviewer.j2", message=message, brief_json=brief.model_dump(), scope_json=scope.model_dump(), observations_json=_observations(traces), plan_json=plan.model_dump())
        try:
            result = ReviewResult.model_validate(self.llm.chat_json([{"role": "user", "content": prompt}], temperature=0.1, max_tokens=1400))
        except ValidationError as exc:
            raise AgentOutputError(f"审稿结果校验失败：{exc.errors()[0].get('msg')}") from exc
        except Exception as exc:
            if isinstance(exc, (AgentOutputError, LLMError)): raise
            raise AgentOutputError(f"Reviewer 失败：{type(exc).__name__}") from exc
        result.approved = bool(result.approved and min(result.alignment_score, result.safety_score, result.feasibility_score, result.assessment_score) >= 4)
        return result
