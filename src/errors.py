class TeachingAgentError(Exception):
    """项目内可预期错误基类。"""


class ConfigError(TeachingAgentError):
    pass


class LLMError(TeachingAgentError):
    pass


class MemoryError(TeachingAgentError):
    pass


class ToolError(TeachingAgentError):
    pass


class AgentOutputError(TeachingAgentError):
    pass
