"""本地课程资源工具：大纲、活动模板、评价模板、课程边界指南。严格参数校验。"""
from __future__ import annotations
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Callable
from .errors import ToolError


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., dict]


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ToolError(f"工具重复注册：{spec.name}")
        self._specs[spec.name] = spec

    def openai_tools(self) -> list[dict[str, Any]]:
        return [{"type": "function", "function": {"name": s.name, "description": s.description, "parameters": s.parameters}} for s in self._specs.values()]

    def execute(self, name: str, arguments: dict[str, Any]) -> dict:
        if name not in self._specs:
            raise ToolError(f"未注册工具：{name}")
        if not isinstance(arguments, dict):
            raise ToolError("工具参数必须是对象。")
        try:
            result = self._specs[name].handler(**arguments)
        except (TypeError, ValueError, KeyError) as exc:
            raise ToolError(f"工具 {name} 参数错误或执行失败：{exc}") from exc
        if not isinstance(result, dict):
            raise ToolError(f"工具 {name} 必须返回对象。")
        return result


class TeachingToolkit:
    def __init__(self, data_dir: Path, registry: ToolRegistry) -> None:
        data_dir = Path(data_dir)
        self.outline = json.loads((data_dir / "course_outline.json").read_text(encoding="utf-8"))
        self.activities = json.loads((data_dir / "activity_bank.json").read_text(encoding="utf-8"))
        self.assessments = json.loads((data_dir / "assessment_bank.json").read_text(encoding="utf-8"))
        self.guidelines = json.loads((data_dir / "teaching_guidelines.json").read_text(encoding="utf-8"))
        units = list(self.outline["units"])
        acts = list(self.activities)
        kinds = list(self.assessments)
        registry.register(ToolSpec("get_course_outline", "返回大学生心理健康教育课程本地大纲中的单元目标、核心知识与前后衔接，用于目标对齐。", {"type": "object", "properties": {"unit": {"type": "string", "enum": units}}, "required": ["unit"], "additionalProperties": False}, self.get_course_outline))
        registry.register(ToolSpec("get_activity_template", "返回本地课堂活动模板：适用单元、分钟建议、步骤、材料、包容性与去标识化注意事项。", {"type": "object", "properties": {"activity_id": {"type": "string", "enum": acts}}, "required": ["activity_id"], "additionalProperties": False}, self.get_activity_template))
        registry.register(ToolSpec("get_assessment_template", "返回与课程单元对齐的出口条/评价要点模板，用于检验学习目标。", {"type": "object", "properties": {"kind": {"type": "string", "enum": kinds}}, "required": ["kind"], "additionalProperties": False}, self.get_assessment_template))
        registry.register(ToolSpec("get_teaching_guidelines", "返回心理健康教育课程通用教学边界：非治疗、自愿参与、不强制自我暴露、创伤知情、转介与隐私保护。", {"type": "object", "properties": {}, "additionalProperties": False}, self.get_teaching_guidelines))

    def get_course_outline(self, unit: str) -> dict:
        if unit not in self.outline["units"]: raise ValueError("未知课程单元")
        return {"ok": True, "source_type": "local_course_outline", "course_name": self.outline["course_name"], "audience": self.outline["audience"], "unit": self.outline["units"][unit]["unit"], **self.outline["units"][unit]}

    def get_activity_template(self, activity_id: str) -> dict:
        if activity_id not in self.activities: raise ValueError("未知活动模板")
        return {"ok": True, "source_type": "local_activity_bank", "activity_id": activity_id, **self.activities[activity_id]}

    def get_assessment_template(self, kind: str) -> dict:
        if kind not in self.assessments: raise ValueError("未知评价模板")
        return {"ok": True, "source_type": "local_assessment_bank", "assessment_id": kind, **self.assessments[kind]}

    def get_teaching_guidelines(self) -> dict:
        return {"ok": True, "source_type": "local_teaching_guidelines", **self.guidelines}
