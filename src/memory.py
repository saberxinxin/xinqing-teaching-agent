"""教师长期偏好记忆：显式同意、只存教学偏好与教案摘要、可查看可删除。"""
from __future__ import annotations
import re
from datetime import datetime
from pathlib import Path
from .errors import MemoryError
from .models import LessonPlan, LessonSummary, SessionRecord, TeacherMemory

ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,40}$")


class MemoryStore:
    def __init__(self, teacher_dir: Path, session_dir: Path, max_summaries: int = 6) -> None:
        self.teacher_dir = Path(teacher_dir); self.session_dir = Path(session_dir); self.max_summaries = max_summaries
        self.teacher_dir.mkdir(parents=True, exist_ok=True); self.session_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def valid_id(teacher_id: str) -> str:
        if not ID_RE.fullmatch(teacher_id or ""):
            raise MemoryError("teacher_id 只能是2～40位字母、数字、下划线或连字符（演示使用化名拼音）。")
        return teacher_id

    def path_for(self, teacher_id: str) -> Path:
        return self.teacher_dir / f"{self.valid_id(teacher_id)}.json"

    def exists(self, teacher_id: str) -> bool:
        return self.path_for(teacher_id).is_file()

    def create(self, teacher_id: str, display_name: str, consent: bool) -> TeacherMemory:
        self.valid_id(teacher_id)
        if not consent:
            raise MemoryError("创建长期教师偏好记忆前必须显式同意（--consent）。如只需当次设计，可用 --ephemeral。")
        existing = self.load(teacher_id)
        if existing:
            existing.display_name = display_name or existing.display_name
            existing.consent = True
            return existing
        memory = TeacherMemory(teacher_id=teacher_id, display_name=display_name or "老师", consent=True)
        self.save(memory)
        return memory

    def load(self, teacher_id: str) -> TeacherMemory | None:
        p = self.path_for(teacher_id)
        if not p.exists():
            return None
        try:
            memory = TeacherMemory.model_validate_json(p.read_text(encoding="utf-8"))
        except Exception as exc:
            raise MemoryError(f"教师记忆校验失败：{type(exc).__name__}") from exc
        if memory.teacher_id != teacher_id or not memory.consent:
            raise MemoryError("教师记忆标识或同意状态不一致；拒绝使用。")
        return memory

    def save(self, memory: TeacherMemory) -> Path:
        p = self.path_for(memory.teacher_id); tmp = p.with_suffix(".json.tmp")
        memory.updated_at = datetime.now().astimezone().isoformat(timespec="seconds")
        tmp.write_text(memory.model_dump_json(indent=2), encoding="utf-8"); tmp.replace(p)
        return p

    def update_after_session(self, memory: TeacherMemory, record: SessionRecord, preferences: list[str]) -> TeacherMemory:
        if not memory.consent:
            raise MemoryError("教师未同意长期记忆，禁止写入。")
        if record.brief and record.plan and record.approved and record.mode == "normal":
            for item in preferences:
                item = item.strip()
                if item and item not in memory.preferences:
                    memory.preferences.append(item)
            memory.preferences = memory.preferences[-10:]
            plan = record.plan
            summary = LessonSummary(session_id=record.session_id, timestamp=record.timestamp, topic=record.brief.topic, title=plan.title, duration_minutes=sum(s.minutes for s in plan.segments), objectives=[o.text for o in plan.objectives[:2]], activity_titles=[s.title for s in plan.segments if s.phase in {"体验", "反思"}])
            memory.summaries.append(summary); memory.summaries = memory.summaries[-self.max_summaries:]
            memory.active_plan = plan; memory.interaction_count += 1
            memory.updated_at = datetime.now().astimezone().isoformat(timespec="seconds")
            self.save(memory)
        return memory

    def save_session(self, record: SessionRecord) -> Path:
        self.valid_id(record.teacher_id)
        p = self.session_dir / f"{record.teacher_id}_{record.session_id}.json"
        p.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        return p

    def memory_context(self, memory: TeacherMemory | None) -> dict:
        if not memory:
            return {"has_memory": False}
        recent = [s.model_dump() for s in memory.summaries[-3:]]
        last_title = memory.active_plan.title if memory.active_plan else ""
        return {"has_memory": True, "display_name": memory.display_name, "preferences": list(memory.preferences), "recent_summaries": recent, "last_lesson_title": last_title, "interaction_count": memory.interaction_count}

    def delete_teacher(self, teacher_id: str) -> dict:
        tid = self.valid_id(teacher_id); removed_user = 0; removed_sessions = 0
        p = self.path_for(tid)
        if p.is_file(): p.unlink(); removed_user = 1
        for s in self.session_dir.glob(f"{tid}_*.json"):
            s.unlink(); removed_sessions += 1
        return {"teacher_profile_removed": removed_user, "session_records_removed": removed_sessions}
