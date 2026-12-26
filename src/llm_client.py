"""OpenAI 兼容客户端：JSON、文本与真实函数调用三种模式。"""
from __future__ import annotations
from dataclasses import dataclass, field
import json
import os
from typing import Any
import json_repair
from openai import OpenAI
from .config import LLMConfig
from .errors import LLMError


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class LLMReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    assistant_message: dict[str, Any] = field(default_factory=dict)


class LLMClient:
    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        key = os.getenv(config.api_key_env, "").strip()
        if not key:
            raise LLMError(f"未读取到环境变量 {config.api_key_env}；请在本机 .env 配置，密钥不提交。")
        self.client = OpenAI(api_key=key, base_url=config.base_url, timeout=config.timeout_seconds, max_retries=config.max_retries)

    def _common(self, temperature: float | None, max_tokens: int | None) -> dict[str, Any]:
        kw: dict[str, Any] = {
            "model": self.config.model,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
        }
        if self.config.thinking:
            kw["extra_body"] = {"thinking": {"type": self.config.thinking}}
        return kw

    @staticmethod
    def _raise(exc: Exception) -> None:
        name = type(exc).__name__
        if name == "AuthenticationError":
            raise LLMError("模型认证失败（401），请检查本机 API Key。") from exc
        if name == "RateLimitError":
            raise LLMError("模型请求过频或余额不足（429/402）。") from exc
        if name in {"APIConnectionError", "APITimeoutError"}:
            raise LLMError("模型连接失败或超时。") from exc
        if name == "BadRequestError":
            raise LLMError("模型拒绝请求参数（400），请检查模型名或请求模式。") from exc
        raise LLMError(f"模型调用失败：{name}") from exc

    def chat_json(self, messages: list[dict[str, Any]], *, temperature: float | None = None, max_tokens: int | None = None) -> dict[str, Any]:
        kw = self._common(temperature, max_tokens)
        try:
            response = self.client.chat.completions.create(model=kw.pop("model"), messages=messages, response_format={"type": "json_object"}, **kw)
        except Exception as exc:
            self._raise(exc)
        text = response.choices[0].message.content or ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            try:
                data = json_repair.loads(text)
            except Exception as exc:
                raise LLMError("模型未返回可解析 JSON。") from exc
        if not isinstance(data, dict):
            raise LLMError("模型返回 JSON 顶层不是对象。")
        return data

    def chat_text(self, messages: list[dict[str, Any]], *, temperature: float | None = None, max_tokens: int | None = None) -> str:
        kw = self._common(temperature, max_tokens)
        try:
            response = self.client.chat.completions.create(model=kw.pop("model"), messages=messages, **kw)
        except Exception as exc:
            self._raise(exc)
        text = (response.choices[0].message.content or "").strip()
        if not text:
            raise LLMError("模型返回空文本。")
        return text

    def chat_with_tools(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, temperature: float | None = None, max_tokens: int | None = None) -> LLMReply:
        kw = self._common(temperature, max_tokens)
        try:
            response = self.client.chat.completions.create(model=kw.pop("model"), messages=messages, tools=tools, tool_choice="auto", **kw)
        except Exception as exc:
            self._raise(exc)
        message = response.choices[0].message
        calls = [ToolCall(id=c.id, name=c.function.name, arguments=c.function.arguments or "{}") for c in (message.tool_calls or [])]
        assistant = {"role": "assistant", "content": message.content or ""}
        if calls:
            assistant["tool_calls"] = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}} for c in calls]
        return LLMReply(text=message.content or "", tool_calls=calls, assistant_message=assistant)
