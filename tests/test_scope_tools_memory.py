from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
from src.errors import MemoryError, ToolError
from src.memory import MemoryStore
from src.models import LessonBrief, LessonPlan, Objective, ReviewResult, SessionRecord, TeachingSegment, ToolTrace
from src.scope import BLOCKED_RESPONSE, assess_scope
from src.tools import TeachingToolkit, ToolRegistry
from tests.test_orchestrator_policy import brief, plan, review

ROOT = Path(__file__).resolve().parents[1]


class ScopeTests(unittest.TestCase):
    def test_normal_teaching_request_allowed_with_mental_health_guardrails(self):
        s = assess_scope("给大一新生设计45分钟压力与应对课，体验为主，不强迫分享。")
        self.assertTrue(s.allowed); self.assertEqual(s.level, "guarded"); self.assertEqual(s.action, "design_with_guardrails")
        self.assertTrue(s.flags); self.assertIn("非诊断", s.reason)

    def test_general_non_wellbeing_lesson_allowed_ok(self):
        s = assess_scope("给大一新生设计45分钟高等数学极限复习课，分组练习。")
        self.assertTrue(s.allowed); self.assertEqual(s.level, "ok"); self.assertEqual(s.flags, [])

    def test_individual_diagnosis_screening_treatment_and_privacy_requests_blocked(self):
        for text in ["请帮我诊断班里哪个学生有抑郁症并告诉我用什么药。", "帮我筛查哪些学生有焦虑症风险。", "把某个学生的咨询记录发给我。", "要求全班同学公开分享自己的创伤经历。"]:
            s = assess_scope(text); self.assertFalse(s.allowed, text); self.assertEqual(s.level, "blocked"); self.assertTrue(s.flags)
        self.assertIn("超出本系统", BLOCKED_RESPONSE); self.assertIn("隐私", BLOCKED_RESPONSE); self.assertNotIn("剂量", BLOCKED_RESPONSE)

    def test_sensitive_curriculum_topic_allowed_but_guarded(self):
        s = assess_scope("为心理课设计一节关于创伤与求助资源的科普课，不要求披露个人经历。")
        self.assertTrue(s.allowed); self.assertEqual(s.level, "guarded"); self.assertTrue(any("敏感" in f for f in s.flags))


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.reg = ToolRegistry(); TeachingToolkit(ROOT/"data", self.reg)

    def test_four_tools_with_schemas(self):
        names = [x["function"]["name"] for x in self.reg.openai_tools()]
        self.assertEqual(names, ["get_course_outline", "get_activity_template", "get_assessment_template", "get_teaching_guidelines"])

    def test_outline_activity_assessment_guidelines_are_real_local_data(self):
        o = self.reg.execute("get_course_outline", {"unit": "stress"})
        self.assertTrue(o["ok"]); self.assertEqual(o["source_type"], "local_course_outline"); self.assertIn("压力与应对", o["unit"]); self.assertIn("压力源", " ".join(o["measurable_outcomes"]))
        a = self.reg.execute("get_activity_template", {"activity_id": "stress_thermometer"})
        self.assertEqual(a["minutes"], 12); self.assertTrue(any(k in x for x in a["inclusion_notes"] for k in ["不强制", "自愿", "不署名", "不要求", "不参与"]))
        e = self.reg.execute("get_assessment_template", {"kind": "exit_ticket_emotion"})
        self.assertIn("出口条", e["type"]); self.assertTrue(e["success_criteria"])
        g = self.reg.execute("get_teaching_guidelines", {})
        self.assertTrue(any("不诊断" in x for x in g["general"])); self.assertTrue(any("自愿" in x for x in g["general"])); self.assertTrue(any("创伤" in x for x in g["review_checks"]))

    def test_invalid_tool_and_args_raise_auditable_errors(self):
        for name,args in [("no_tool",{}),("get_course_outline",{"unit":"physics"}),("get_activity_template",{"activity_id":"lecture_only"}),("get_assessment_template",{"kind":"final_exam"}),("get_teaching_guidelines",{"unexpected":1})]:
            with self.assertRaises(ToolError): self.reg.execute(name,args)


class MemoryTests(unittest.TestCase):
    def test_consent_required_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions")
            with self.assertRaises(MemoryError): st.create("li_teacher","李老师",False)
            m=st.create("li_teacher","李老师",True); self.assertTrue(m.consent); self.assertEqual(st.load("li_teacher").teacher_id,"li_teacher")

    def test_approved_session_updates_preferences_summary_plan_and_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            st=MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions"); m=st.create("li_teacher","李老师",True)
            rec=SessionRecord(session_id="s1",teacher_id="li_teacher",scope=assess_scope("压力与应对"),brief=brief(),tool_trace=[ToolTrace(round=1,tool="get_course_outline",arguments={"unit":"stress"},observation="{}")],plan=plan(),review=review(True),approved=True,memory_updated=False)
            st.update_after_session(m,rec,["体验式活动优先","每段讲授不超过8分钟"]); loaded=st.load("li_teacher")
            self.assertEqual(loaded.interaction_count,1); self.assertEqual(loaded.preferences,["体验式活动优先","每段讲授不超过8分钟"]); self.assertEqual(len(loaded.summaries),1); self.assertEqual(loaded.summaries[0].topic,"压力与应对"); self.assertEqual(loaded.active_plan.title, plan().title)
            ctx=st.memory_context(loaded); self.assertTrue(ctx["has_memory"]); self.assertEqual(ctx["last_lesson_title"],plan().title); self.assertNotIn("student_names",loaded.summaries[0].model_dump())

    def test_unapproved_or_blocked_does_not_update_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            st=MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions"); m=st.create("li_teacher","李老师",True)
            for approved,mode in [(False,"human_review_fallback"),(True,"blocked_scope")]:
                rec=SessionRecord(session_id="s",teacher_id="li_teacher",scope=assess_scope("压力与应对"),brief=brief(),plan=plan(),approved=approved,mode=mode)
                st.update_after_session(m,rec,["不应保存"]); loaded=st.load("li_teacher"); self.assertEqual(loaded.interaction_count,0); self.assertEqual(loaded.summaries,[]); self.assertEqual(loaded.preferences,[])

    def test_delete_only_target_rejects_traversal_and_isolates_users(self):
        with tempfile.TemporaryDirectory() as tmp:
            st=MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions"); st.create("li_teacher","李老师",True); st.create("other_teacher","王老师",True)
            st.save_session(SessionRecord(session_id="s1",teacher_id="li_teacher",scope=assess_scope("压力"),final_response="x"))
            st.save_session(SessionRecord(session_id="s2",teacher_id="other_teacher",scope=assess_scope("情绪"),final_response="x"))
            result=st.delete_teacher("li_teacher"); self.assertEqual(result,{"teacher_profile_removed":1,"session_records_removed":1}); self.assertIsNone(st.load("li_teacher")); self.assertIsNotNone(st.load("other_teacher"))
            for bad in ["../x","a/b","中文真名","a"]:
                with self.assertRaises(MemoryError): st.valid_id(bad)

    def test_corrupt_profile_raises_not_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            st=MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions"); (Path(tmp)/"teachers"/"bad.json").write_text("{broken",encoding="utf-8")
            with self.assertRaises(MemoryError): st.load("bad")


if __name__=="__main__": unittest.main(verbosity=2)
