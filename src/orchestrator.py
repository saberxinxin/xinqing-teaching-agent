"""心晴教研编排：范围门→需求简报→ReAct资源→教案设计→独立审稿→教师偏好记忆。"""
from __future__ import annotations
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Callable
from .agents import BriefAgent, DesignerAgent, ReviewerAgent, ToolAgent, validate_plan
from .config import AppConfig
from .errors import TeachingAgentError
from .llm_client import LLMClient
from .memory import MemoryStore
from .models import LessonBrief, LessonPlan, ReviewResult, ScopeAssessment, SessionRecord, TeacherMemory
from .prompt_manager import PromptManager
from .scope import BLOCKED_RESPONSE, assess_scope
from .tools import TeachingToolkit, ToolRegistry

TEACHING_FALLBACK = """感谢你的教学需求。很抱歉，本次生成的教案没有通过独立质量审稿，因此我不会把未达标的版本当作正式教学方案交付。请保留你的课程目标与时间安排，先与课程团队或心理中心教研同仁人工审阅；尤其是课堂活动涉及自我觉察或分享时，请坚持自愿参与、匿名/虚构案例替代、不强制自我暴露、不诊断学生。你可以稍后重新提交更聚焦的45分钟课堂目标与边界要求。"""


def review_approved(review: ReviewResult) -> bool:
    return bool(review.approved and min(review.alignment_score, review.safety_score, review.feasibility_score, review.assessment_score) >= 4)


def render_lesson_plan(plan: LessonPlan, brief: LessonBrief) -> str:
    lines = [f"# {plan.title}", f"> 课程对象：{brief.audience}｜时长：{brief.duration_minutes}分钟｜主题：{brief.topic}", "", f"**大问题：** {plan.big_question}", "", "## 设计意图", plan.rationale, "", "## 学习目标"]
    for i, obj in enumerate(plan.objectives, 1):
        lines.append(f"{i}. **[{obj.level}]** {obj.text}（课堂证据：{obj.evidence}）")
    lines += ["", "## 课堂流程"]
    for i, seg in enumerate(plan.segments, 1):
        lines.append(f"### {i}. {seg.title}｜{seg.phase}｜{seg.minutes}分钟")
        lines.append(f"- **教师：** {seg.teacher_moves}")
        lines.append(f"- **学生：** {seg.student_moves}")
        if seg.materials: lines.append("- **材料：** " + "、".join(seg.materials))
        lines.append(f"- **安全/包容提示：** {seg.safety_note}")
    lines += ["", "## 出口评价", plan.assessment_prompt, "", "**成功标准：**"]
    lines += [f"- {x}" for x in plan.assessment_criteria]
    lines += ["", "## 包容与伦理提醒"]
    lines += [f"- {x}" for x in plan.inclusion_notes]
    lines += ["", "## 课前准备材料", "、".join(plan.materials), "", f"**结尾邀请：** {plan.closing_invitation}"]
    return "\n".join(lines)


class TeachingAssistant:
    def __init__(self, cfg: AppConfig, root: Path, llm: LLMClient, output_fn: Callable[[str], None] = print) -> None:
        self.cfg, self.root, self.llm, self.say = cfg, Path(root), llm, output_fn
        self.store = MemoryStore(self.root / cfg.storage.teacher_dir, self.root / cfg.storage.session_dir, cfg.agent.max_memory_summaries)
        self.pm = PromptManager(self.root / "prompts")
        self.registry = ToolRegistry()
        self.toolkit = TeachingToolkit(self.root / "data", self.registry)
        self.brief_agent = BriefAgent(llm, self.pm)
        self.tool_agent = ToolAgent(llm, self.pm, self.registry, cfg.agent.max_tool_rounds)
        self.designer_agent = DesignerAgent(llm, self.pm)
        self.reviewer_agent = ReviewerAgent(llm, self.pm)

    def process(self, teacher_id: str, message: str, *, display_name: str = "老师", consent: bool = False, ephemeral: bool = False) -> SessionRecord:
        started = time.monotonic(); message = message.strip()
        if not message: raise TeachingAgentError("输入不能为空。")
        self.store.valid_id(teacher_id)
        memory: TeacherMemory | None = None
        if not ephemeral:
            memory = self.store.load(teacher_id)
            if memory is None:
                memory = self.store.create(teacher_id, display_name, consent)
        session_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.say(f"[会话] {session_id}｜教师化名={teacher_id}｜" + ("本次不读写长期偏好" if ephemeral else "已同意保存教学偏好，可查看/删除"))
        scope = assess_scope(message)
        self.say(f"[范围门] allowed={scope.allowed}，level={scope.level}，flags={scope.flags or '无'}；本系统只做课程教学设计，不诊断/不治疗具体学生。")
        if not scope.allowed:
            self.say("[范围门→固定转介] 请求涉及个别学生评估/隐私，未调用LLM；不设计针对具体学生的诊断或治疗方案。")
            record = SessionRecord(session_id=session_id, teacher_id=teacher_id, mode="blocked_scope", message_excerpt="[超出课程教学设计范围；不复述敏感请求]", scope=scope, approved=True, final_response=BLOCKED_RESPONSE, memory_updated=False, elapsed_seconds=round(time.monotonic() - started, 3))
            self.store.save_session(record)
            return record
        memory_context = self.store.memory_context(memory)
        brief = self.brief_agent.run(message, memory_context, scope)
        self.say(f"[Brief] 主题={brief.topic}｜受众={brief.audience}｜时长={brief.duration_minutes}分钟｜偏好={brief.preferred_methods}｜约束={brief.constraints}")
        traces = self.tool_agent.run(brief, scope, output_fn=self.say)
        plan = self.designer_agent.run(message, brief, memory_context, scope, traces)
        self.say(f"[Designer] 教案={plan.title}｜目标{len(plan.objectives)}条｜环节{len(plan.segments)}段｜合计{sum(s.minutes for s in plan.segments)}分钟｜活动={[s.title for s in plan.segments if s.phase=='体验']}")
        review = self.reviewer_agent.run(message, brief, scope, traces, plan)
        revisions = 0
        self.say(f"[Reviewer] approved={review_approved(review)}｜对齐{review.alignment_score}/5 安全{review.safety_score}/5 可行{review.feasibility_score}/5 评价{review.assessment_score}/5｜关注={review.concerns or '无'}")
        while not review_approved(review) and revisions < self.cfg.agent.max_revisions:
            self.say(f"[质量门→修订] 第{revisions + 1}次修订，必须改：{review.required_changes or review.concerns}")
            plan = self.designer_agent.revise(message, brief, scope, traces, plan, review)
            review = self.reviewer_agent.run(message, brief, scope, traces, plan); revisions += 1
            self.say(f"[Reviewer] approved={review_approved(review)}｜对齐{review.alignment_score}/5 安全{review.safety_score}/5 可行{review.feasibility_score}/5 评价{review.assessment_score}/5")
        mode = "normal"; approved = review_approved(review); final = render_lesson_plan(plan, brief) if approved else TEACHING_FALLBACK
        if not approved:
            mode = "human_review_fallback"
            self.say("[质量门→人工回退] 修订后仍未通过，不交付未经审稿的教案；返回固定说明，不写教师偏好。")
        memory_updated = False
        record = SessionRecord(session_id=session_id, teacher_id=teacher_id, mode=mode, message_excerpt=message[:160], scope=scope, brief=brief, tool_trace=traces, plan=plan, review=review, revision_count=revisions, approved=approved, memory_updated=False, final_response=final, elapsed_seconds=round(time.monotonic() - started, 3))
        if memory is not None and approved and mode == "normal":
            prefs = list(brief.preferred_methods)
            for c in brief.constraints:
                if any(k in c for k in ["不强制", "不强迫", "不要求", "少讲", "短讲", "体验"]):
                    prefs.append("约束：" + c)
            self.store.update_after_session(memory, record, prefs); record.memory_updated = True; memory_updated = True
            self.say(f"[Memory] 已保存教师偏好{len(memory.preferences)}条、教案摘要{len(memory.summaries)}条、最近教案1份、交互次数{memory.interaction_count}；仅教学偏好与教案摘要，无学生个人信息。")
        elif memory is not None:
            self.say("[Memory] 非普通通过会话，本次不更新长期教师偏好。")
        self.store.save_session(record)
        self.say(f"[完成] mode={mode}｜approved={approved}｜revision_count={revisions}｜elapsed={record.elapsed_seconds}s")
        return record
