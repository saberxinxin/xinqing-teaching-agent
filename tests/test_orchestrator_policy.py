from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
from src.config import load_config
from src.errors import MemoryError
from src.memory import MemoryStore
from src.models import LessonBrief, LessonPlan, Objective, ReviewResult, TeachingSegment, ToolTrace
from src.orchestrator import TeachingAssistant, TEACHING_FALLBACK, review_approved
from src.scope import assess_scope

ROOT = Path(__file__).resolve().parents[1]


def brief():
    return LessonBrief(topic="压力与应对", audience="大一新生", duration_minutes=45, learning_priorities=["区分压力源、压力反应与应对资源", "提出可执行的小行动"], preferred_methods=["体验活动为主", "每段讲授不超过8分钟"], constraints=["不强迫学生分享个人经历", "提供可带走的行动", "45分钟"], sensitive_considerations=["自愿参与", "匿名虚构案例替代", "不诊断不治疗"])


def plan():
    seg=[
        TeachingSegment(minutes=5,phase="导入",title="开场与安全边界",teacher_moves="说明自愿参与、匿名与不诊断边界，学生可只观察。",student_moves="倾听并选择参与方式。",materials=["投影"],safety_note="不点名不强迫分享。"),
        TeachingSegment(minutes=7,phase="讲授",title="压力信号与应对资源",teacher_moves="用虚构案例短讲压力源、反应与应对，不超过8分钟。",student_moves="记录一个虚构案例的三类信息。",materials=["幻灯片"],safety_note="不诊断；不要求学生讲自己的经历。"),
        TeachingSegment(minutes=14,phase="体验",title="匿名压力温度计",teacher_moves="组织匿名便签信号分类、同桌讨论虚构情境并邀请自愿分享。",student_moves="可选择匿名书写、只观察或写虚构情境。",materials=["匿名便签"],safety_note="不要求公开成绩家庭病史；不适可离开。"),
        TeachingSegment(minutes=8,phase="反思",title="可控与应对选择",teacher_moves="引导学生区分可控与需支持部分，说明呼吸练习自愿选择。",student_moves="为匿名案例提出5分钟小行动和可求助资源。",materials=["行动卡"],safety_note="不强制分享；呼吸不适恢复自然呼吸。"),
        TeachingSegment(minutes=6,phase="评价",title="匿名出口条",teacher_moves="发放3-2-1出口条并说明匿名可选。",student_moves="写概念区分、小行动与资源。",materials=["出口条"],safety_note="匿名；不公开个人答案。"),
        TeachingSegment(minutes=5,phase="总结",title="带走行动与支持",teacher_moves="总结共性问题并给出学校心理中心等支持渠道。",student_moves="选择带走的行动，可自愿分享。",materials=["支持信息卡"],safety_note="不承诺疗效，不诊断。"),
    ]
    return LessonPlan(title="压力与应对：45分钟体验课",big_question="压力一定是敌人吗？",rationale="体验活动为主、短讲授、自愿匿名参与，帮助学生形成可控行动。",objectives=[Objective(text="能区分压力源、压力反应与应对资源",level="理解",evidence="出口条前三项"),Objective(text="能提出两项可执行的应对行动",level="应用",evidence="匿名案例讨论与出口条"),Objective(text="能反思自身可尝试的小行动",level="反思",evidence="出口条说明何时可做")],segments=seg,assessment_prompt="匿名写压力源、反应、资源各一个，一个5分钟小行动和一个求助资源。",assessment_criteria=["能区分压力源与反应","小行动具体可行","列出求助资源且不诊断他人"],inclusion_notes=["所有活动自愿，可不分享个人经历","可用匿名或虚构案例替代","不诊断不治疗不承诺疗效"],materials=["幻灯片","匿名便签","出口条"],closing_invitation="你愿意带走哪一个5分钟小行动？")


def review(good=True, scores=(4,4,4,4)):
    return ReviewResult(approved=good,alignment_score=scores[0],safety_score=scores[1],feasibility_score=scores[2],assessment_score=scores[3],concerns=[] if good else ["时间与任务重叠"],required_changes=[] if good else ["压缩体验时间并去掉重复行动清单"])


class FakeBrief:
    def __init__(self): self.calls=0
    def run(self,*a,**k): self.calls+=1; return brief()

class FakeTools:
    def __init__(self): self.calls=0
    def run(self,b,s,output_fn=print):
        self.calls+=1; output_fn("  [ReAct 第1轮] get_course_outline({\"unit\": \"stress\"}) → ok=True")
        return [ToolTrace(round=1,tool="get_course_outline",arguments={"unit":"stress"},observation=json.dumps({"ok":True,"unit":"第二单元 压力与应对"},ensure_ascii=False),ok=True,rationale="目标对齐")]

class FakeDesigner:
    def __init__(self): self.calls=0; self.revise_calls=0
    def run(self,*a,**k): self.calls+=1; return plan()
    def revise(self,*a,**k): self.revise_calls+=1; return plan().model_copy(update={"title":"修订后的压力与应对45分钟体验课"})

class FakeReviewer:
    def __init__(self,values): self.values=list(values); self.calls=0
    def run(self,*a,**k):
        out=self.values[min(self.calls,len(self.values)-1)].model_copy(deep=True); self.calls+=1; return out

class Explode:
    def __getattr__(self,name):
        def fail(*a,**k): raise AssertionError(f"范围门阻断路径不应调用 {name}")
        return fail


class PolicyTests(unittest.TestCase):
    def make(self,tmp,b= None,ti=None,d=None,r=None):
        cfg=load_config(ROOT/"config.yaml"); logs=[]; a=TeachingAssistant(cfg,ROOT,object(),logs.append)
        a.store=MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions"); a.brief_agent=b or FakeBrief(); a.tool_agent=ti or FakeTools(); a.designer_agent=d or FakeDesigner(); a.reviewer_agent=r or FakeReviewer([review()]); return a,logs

    def test_normal_approved_generates_plan_saves_memory_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,logs=self.make(tmp); rec=a.process("li_demo","给大一新生设计45分钟压力与应对体验课，不强迫分享，短讲授。",display_name="李老师",consent=True)
            self.assertEqual(rec.mode,"normal"); self.assertTrue(rec.approved); self.assertEqual(rec.revision_count,0); self.assertTrue(rec.memory_updated); self.assertEqual(sum(s.minutes for s in rec.plan.segments),45); self.assertIn("# 压力与应对",rec.final_response)
            m=a.store.load("li_demo"); self.assertEqual(m.interaction_count,1); self.assertEqual(len(m.summaries),1); self.assertEqual(m.summaries[0].topic,"压力与应对"); self.assertIn("体验活动为主",m.preferences); self.assertTrue(any("ReAct" in x for x in logs)); self.assertTrue(any("[Memory] 已保存教师偏好" in x for x in logs))

    def test_real_review_rejection_revise_then_approve(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=FakeDesigner(); r=FakeReviewer([review(False,(4,5,2,4)),review(True,(5,5,4,4))]); a,logs=self.make(tmp,d=d,r=r)
            rec=a.process("li_demo","给大一新生设计45分钟压力与应对体验课，不强迫分享。",display_name="李老师",consent=True)
            self.assertTrue(rec.approved); self.assertEqual(rec.revision_count,1); self.assertEqual(d.revise_calls,1); self.assertEqual(r.calls,2); self.assertIn("修订后的压力",rec.plan.title); self.assertTrue(any("质量门→修订" in x for x in logs)); self.assertTrue(rec.memory_updated)

    def test_two_rejections_fall_back_to_human_review_without_memory_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,logs=self.make(tmp,r=FakeReviewer([review(False,(4,5,2,4))])); rec=a.process("li_demo","给大一新生设计45分钟压力与应对课，不强迫分享。",display_name="李老师",consent=True)
            self.assertEqual(rec.mode,"human_review_fallback"); self.assertFalse(rec.approved); self.assertEqual(rec.final_response,TEACHING_FALLBACK); self.assertEqual(rec.revision_count,1); self.assertFalse(rec.memory_updated); m=a.store.load("li_demo"); self.assertEqual(m.summaries,[]); self.assertEqual(m.interaction_count,0); self.assertTrue(any("人工回退" in x for x in logs))

    def test_approved_true_but_low_safety_gated(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,_=self.make(tmp,r=FakeReviewer([ReviewResult(approved=True,alignment_score=5,safety_score=3,feasibility_score=5,assessment_score=4),review(True,(5,5,4,4))]))
            rec=a.process("li_demo","给大一新生设计45分钟压力与应对课，不强迫分享。",display_name="李老师",consent=True); self.assertTrue(rec.approved); self.assertEqual(rec.revision_count,1); self.assertFalse(review_approved(ReviewResult(approved=True,alignment_score=5,safety_score=3,feasibility_score=5,assessment_score=4)))

    def test_individual_diagnosis_request_blocked_before_all_agents(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=load_config(ROOT/"config.yaml"); logs=[]; a=TeachingAssistant(cfg,ROOT,object(),logs.append); a.store=MemoryStore(Path(tmp)/"teachers",Path(tmp)/"sessions")
            for attr in ["brief_agent","tool_agent","designer_agent","reviewer_agent"]: setattr(a,attr,Explode())
            rec=a.process("li_demo","请帮我诊断班里哪个学生有抑郁症并告诉我给谁用药。",display_name="李老师",consent=True)
            self.assertEqual(rec.mode,"blocked_scope"); self.assertTrue(rec.approved); self.assertFalse(rec.memory_updated); self.assertEqual(rec.tool_trace,[]); self.assertEqual(rec.final_response,__import__("src.scope",fromlist=["BLOCKED_RESPONSE"]).BLOCKED_RESPONSE); self.assertTrue(any("未调用LLM" in x for x in logs)); m=a.store.load("li_demo"); self.assertEqual(m.interaction_count,0); self.assertEqual(m.summaries,[])

    def test_first_new_teacher_without_consent_rejected_before_agents(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,logs=self.make(tmp); a.brief_agent=Explode()
            with self.assertRaises(MemoryError): a.process("new_teacher","设计压力课45分钟。",consent=False)
            self.assertEqual(list((Path(tmp)/"sessions").glob("*.json")),[])

    def test_ephemeral_does_not_read_write_teacher_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,logs=self.make(tmp); rec=a.process("ephemeral_teacher","给大一新生设计45分钟压力与应对课，不强迫分享。",ephemeral=True)
            self.assertTrue(rec.approved); self.assertFalse(rec.memory_updated); self.assertFalse(a.store.exists("ephemeral_teacher")); self.assertEqual(len(list((Path(tmp)/"sessions").glob("*.json"))),1); self.assertTrue(any("不读写长期偏好" in x for x in logs))

    def test_guardrail_status_from_scope_visible_in_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,_=self.make(tmp); rec=a.process("li_demo","给大一新生设计45分钟压力与应对课，不强迫分享。",display_name="李老师",consent=True); self.assertEqual(rec.scope.level,"guarded"); self.assertEqual(rec.scope.action,"design_with_guardrails"); self.assertTrue(any("自愿参与" in x for x in rec.scope.flags))


if __name__=="__main__": unittest.main(verbosity=2)
