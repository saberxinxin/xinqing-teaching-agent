from __future__ import annotations
from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .errors import ConfigError


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = "deepseek-v4-flash"
    base_url: str = "https://api.deepseek.com"
    api_key_env: str = "DEEPSEEK_API_KEY"
    temperature: float = 0.35
    max_tokens: int = 3500
    timeout_seconds: float = 120.0
    max_retries: int = 1
    thinking: str | None = "disabled"


class AgentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_tool_rounds: int = Field(default=3, ge=1, le=6)
    max_revisions: int = Field(default=1, ge=0, le=2)
    max_memory_summaries: int = Field(default=6, ge=1, le=30)


class StorageConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_dir: str = "data/teachers"
    session_dir: str = "data/sessions"


class OptionalSearchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    tavily_api_key_env: str = "TAVILY_API_KEY"


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm: LLMConfig = Field(default_factory=LLMConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    optional_search: OptionalSearchConfig = Field(default_factory=OptionalSearchConfig)


def load_config(path: Path) -> AppConfig:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"读取配置失败：{exc}") from exc
    try:
        return AppConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"配置校验失败：{exc}") from exc
