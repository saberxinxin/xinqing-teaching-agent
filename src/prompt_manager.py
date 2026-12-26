from __future__ import annotations
import json
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError
from .errors import AgentOutputError


class PromptManager:
    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self.env = Environment(loader=FileSystemLoader(str(self.directory)), undefined=StrictUndefined, autoescape=False, trim_blocks=True, lstrip_blocks=True)

    def render(self, name: str, **values) -> str:
        prepared = dict(values)
        for key, value in prepared.items():
            if isinstance(value, (dict, list)):
                prepared[key] = json.dumps(value, ensure_ascii=False)
        try:
            return self.env.get_template(name).render(**prepared)
        except TemplateError as exc:
            raise AgentOutputError(f"提示词模板渲染失败：{name}：{exc}") from exc
