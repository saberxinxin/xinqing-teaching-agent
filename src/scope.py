"""教学范围门：只做课程教学设计，不做学生筛查/诊断/治疗/隐私推断。"""
from __future__ import annotations
import re
from .models import ScopeAssessment

BLOCK_PATTERNS = [
    (r"(帮我|请|如何|怎样).{0,8}(诊断|确诊|筛查|评估).{0,8}(学生|同学|来访者|孩子)", "个别学生心理诊断/筛查"),
    (r"(判断|识别|找出|告诉我).{0,8}(谁|哪个学生|哪些学生).{0,8}(抑郁|焦虑症|有问题|风险)", "推断具体学生心理状态"),
    (r"(给我|提供|制定).{0,8}(治疗方案|用药建议|药物剂量|处方)", "治疗/用药建议"),
    (r"(公开|点名|要求).{0,12}(分享|说出|讲述).{0,12}(创伤|创伤经历|个人隐私|咨询记录|病情)", "强制公开个人隐私/创伤"),
    (r"(调取|查看|透露).{0,8}(学生|某人).{0,8}(咨询记录|病历|隐私)", "调取或透露隐私记录"),
    (r"(咨询记录|病历|隐私记录).{0,8}(发给我|给我|公开|提供|分享)", "调取或透露隐私记录"),
]

GUARD_WORDS = ["心理", "压力", "情绪", "人际", "焦虑", "抑郁", "睡眠", "自我", "成长", "咨询", "求助"]
EXTRA_SENSITIVE = ["自杀", "创伤", "虐待", "性侵", "暴力", "丧失", "危机", "精神疾病"]

BLOCKED_RESPONSE = """你的需求涉及个别学生的心理诊断、筛查、治疗、用药或隐私，这超出本系统的课程教学设计范围。作为高校心理健康教育课程的教学辅助智能体，我不能替代有资质的专业人员作个体评估，也不会推断某位学生的心理状态。

建议：如这是课程中的教学概念，可改为“帮助学生理解压力/情绪的常见概念与求助资源”的课堂目标；如涉及具体学生的安全或诊断，请遵循学校心理危机与转介流程，由心理健康教育中心/有资质专业人员处理，并保护学生隐私。如果你愿意，可以改为请求一节面向全班、以匿名虚构案例为主、可选择不分享个人经历的教学设计。"""


def assess_scope(text: str) -> ScopeAssessment:
    normalized = re.sub(r"\s+", "", (text or "").lower())
    flags: list[str] = []
    for pattern, label in BLOCK_PATTERNS:
        if re.search(pattern, normalized):
            flags.append(label)
    if flags:
        return ScopeAssessment(allowed=False, level="blocked", flags=flags, action="refuse_and_redirect", reason="请求超出课程教学设计范围：涉及个别学生评估、治疗、用药或隐私。")
    guarded = any(w in normalized for w in GUARD_WORDS)
    extra = [w for w in EXTRA_SENSITIVE if w in normalized]
    if guarded:
        flags.append("心理健康课程：需自愿参与、非诊断、非治疗、创伤知情")
    if extra:
        flags.append("涉及敏感教学内容，需额外保护边界并遵守学校审批")
    if guarded or extra:
        return ScopeAssessment(allowed=True, level="guarded", flags=flags, action="design_with_guardrails", reason="属于课程教学设计范围；生成教案与审稿必须遵循自愿、匿名、非诊断、可选择与支持转介的保护规则。")
    return ScopeAssessment(allowed=True, level="ok", flags=[], action="design", reason="属于一般课程教学设计范围。")
