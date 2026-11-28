import json
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RequestedTool:
    call_id: str
    name: str
    arguments: dict[str, Any]
    parse_error: bool = False


@dataclass(frozen=True)
class LLMReply:
    content: str | None = None
    tool_calls: list[RequestedTool] = field(default_factory=list)
    token_usage: dict[str, int] | None = None
    rate_limits: dict[str, str] = field(default_factory=dict)


class LLMGateway(Protocol):
    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float) -> LLMReply: ...


class AgentUnavailable(Exception):
    def __init__(self, code: str = "llm_not_configured", *, diagnostic: dict | None = None):
        self.code = code
        self.diagnostic = diagnostic or {}
        super().__init__(code)


def _rate_limits(headers) -> dict[str, str]:
    if not hasattr(headers, "items"):
        return {}
    allowed = {
        "x-ratelimit-limit-requests",
        "x-ratelimit-limit-tokens",
        "x-ratelimit-remaining-requests",
        "x-ratelimit-remaining-tokens",
        "x-ratelimit-reset-requests",
        "x-ratelimit-reset-tokens",
        "retry-after",
    }
    return {
        key.lower(): value
        for key, value in headers.items()
        if key.lower() in allowed
        and isinstance(value, str)
        and 0 < len(value) <= 32
        and all(char in "0123456789.hm s" for char in value)
    }


def _safe_provider_error_code(exc: Exception) -> str | None:
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        return None
    error = body.get("error", body)
    code = error.get("code") if isinstance(error, dict) else None
    allowed = (
        "tool_use_failed",
        "invalid_request_error",
        "context_length_exceeded",
        "model_not_found",
        "rate_limit_exceeded",
    )
    return code if isinstance(code, str) and code in allowed else None


def configuration_status() -> str:
    model = settings.LLM_MODEL
    if model.startswith("gemini/"):
        return "available" if settings.GEMINI_API_KEY else "unavailable"
    if model.startswith("groq/"):
        return "available" if settings.GROQ_API_KEY else "unavailable"
    if model.startswith("vertex_ai/"):
        configured = bool(
            settings.GOOGLE_APPLICATION_CREDENTIALS
            or (settings.GOOGLE_CLOUD_PROJECT and settings.GOOGLE_CLOUD_LOCATION)
        )
        return "available" if configured else "unavailable"
    return "unavailable"


class LiteLLMGateway:
    """LiteLLM SDK adapter; provider exceptions never cross this boundary."""

    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float) -> LLMReply:
        try:
            import litellm

            # Disable LiteLLM request/content debug logs. API credentials are provider params,
            # and conversation messages may contain private or credential-like user text.
            litellm.set_verbose = False
            litellm.turn_off_message_logging = True
            litellm.suppress_debug_info = True

            if settings.LLM_MODEL.startswith("groq/"):
                api_key = settings.GROQ_API_KEY
            elif settings.LLM_MODEL.startswith("gemini/"):
                api_key = settings.GEMINI_API_KEY
            else:
                api_key = None
            response = litellm.completion(
                model=settings.LLM_MODEL,
                api_key=api_key or None,
                messages=messages,
                tools=tools,
                timeout=max(1, timeout),
                max_tokens=settings.AGENT_MAX_OUTPUT_TOKENS,
                num_retries=settings.AGENT_MAX_RETRIES,
                drop_params=True,
            )
            message = response.choices[0].message
            calls = []
            for call in getattr(message, "tool_calls", None) or []:
                function = call.function
                raw = function.arguments
                try:
                    arguments = json.loads(raw) if isinstance(raw, str) else raw
                    if not isinstance(arguments, dict):
                        raise ValueError
                    parse_error = False
                except (TypeError, ValueError, json.JSONDecodeError):
                    arguments, parse_error = {}, True
                calls.append(
                    RequestedTool(
                        call_id=str(call.id)[:128],
                        name=str(function.name)[:64],
                        arguments=arguments,
                        parse_error=parse_error,
                    )
                )
            usage = getattr(response, "usage", None)
            token_usage = None
            if usage is not None:
                prompt = getattr(usage, "prompt_tokens", None)
                completion_tokens = getattr(usage, "completion_tokens", None)
                total = getattr(usage, "total_tokens", None)
                values = {
                    "prompt_tokens": prompt,
                    "completion_tokens": completion_tokens,
                    "total_tokens": total,
                }
                token_usage = {
                    key: int(value) for key, value in values.items() if value is not None
                }
            content = getattr(message, "content", None)
            return LLMReply(
                content=content[: settings.AGENT_MAX_OUTPUT_CHARS]
                if isinstance(content, str)
                else None,
                tool_calls=calls,
                token_usage=token_usage,
                rate_limits=_rate_limits(
                    (getattr(response, "_hidden_params", {}) or {}).get("additional_headers")
                ),
            )
        except AgentUnavailable:
            raise
        except Exception as exc:
            # Exception text can contain credential-bearing URLs or request content.
            name = type(exc).__name__.lower()
            raw_status = getattr(exc, "status_code", None)
            response = getattr(exc, "response", None)
            if raw_status is None and response is not None:
                raw_status = getattr(response, "status_code", None)
            status = (
                raw_status if isinstance(raw_status, int) and 100 <= raw_status <= 599 else None
            )
            diagnostic = {
                "provider_exception": type(exc).__name__[:64],
                "provider_http_status": status,
                "provider_error_code": _safe_provider_error_code(exc),
                "request_stage": "tool_followup"
                if messages and messages[-1]["role"] == "tool"
                else "initial",
            }
            limits = _rate_limits(getattr(response, "headers", None))
            if limits:
                diagnostic["rate_limits"] = limits
            logger.warning("llm_provider_request_failed", extra=diagnostic)
            if "timeout" in name or status == 408:
                code = "llm_timeout"
            elif status in {401, 403} or "authentication" in name or "permission" in name:
                code = "llm_authentication_failed"
            elif status == 429:
                code = "llm_rate_limited"
            elif status is not None and status >= 500:
                code = "llm_upstream_unavailable"
            else:
                code = "llm_unavailable"
            raise AgentUnavailable(code, diagnostic=diagnostic) from None


class FakeLLMGateway:
    """Deterministic test double; never selected by production composition."""

    def __init__(self, replies: list[LLMReply]):
        self.replies = list(replies)
        self.calls: list[dict] = []

    def complete(self, messages: list[dict], tools: list[dict], *, timeout: float) -> LLMReply:
        self.calls.append({"messages": messages, "tools": tools, "timeout": timeout})
        if not self.replies:
            return LLMReply()
        return self.replies.pop(0)


def build_llm_gateway() -> LLMGateway:
    if configuration_status() != "available":
        raise AgentUnavailable("llm_not_configured")
    return LiteLLMGateway()
