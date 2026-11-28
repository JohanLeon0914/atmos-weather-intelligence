import sys
from types import SimpleNamespace

import pytest
from django.test import override_settings

from agents.llm import AgentUnavailable, LiteLLMGateway, build_llm_gateway, configuration_status


def response(tool_arguments='{"city_name":"Bogota"}', *, content="safe response"):
    call = SimpleNamespace(
        id="call-123",
        function=SimpleNamespace(name="consultar_clima", arguments=tool_arguments),
    )
    message = SimpleNamespace(content=content, tool_calls=[call])
    usage = SimpleNamespace(prompt_tokens=12, completion_tokens=7, total_tokens=19)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


@override_settings(
    LLM_MODEL="gemini/gemini-test", GEMINI_API_KEY="test-key", AGENT_MAX_OUTPUT_CHARS=12
)
def test_litellm_adapter_normalizes_tool_call_and_disables_verbose_logging(monkeypatch):
    captured = {}

    def completion(**kwargs):
        captured.update(kwargs)
        return response(content="response longer than cap")

    fake = SimpleNamespace(
        completion=completion,
        set_verbose=True,
        turn_off_message_logging=False,
        suppress_debug_info=False,
    )
    monkeypatch.setitem(sys.modules, "litellm", fake)
    reply = LiteLLMGateway().complete([], [], timeout=1.5)
    assert reply.content == "response lon"
    assert reply.tool_calls[0].arguments == {"city_name": "Bogota"}
    assert reply.tool_calls[0].parse_error is False
    assert reply.token_usage["total_tokens"] == 19
    assert captured["model"] == "gemini/gemini-test"
    assert captured["api_key"] == "test-key"
    assert captured["timeout"] == 1.5
    assert fake.set_verbose is False
    assert fake.turn_off_message_logging is True
    assert fake.suppress_debug_info is True


@override_settings(LLM_MODEL="gemini/gemini-test", GEMINI_API_KEY="test-key")
def test_litellm_malformed_tool_json_is_rejected_without_preserving_raw(monkeypatch):
    monkeypatch.setitem(
        sys.modules,
        "litellm",
        SimpleNamespace(completion=lambda **kwargs: response('{"api_key":"secret')),
    )
    reply = LiteLLMGateway().complete([], [], timeout=2)
    assert reply.tool_calls[0].parse_error is True
    assert reply.tool_calls[0].arguments == {}


@pytest.mark.parametrize(
    ("exception_type", "expected"),
    [
        (TimeoutError, "llm_timeout"),
        (PermissionError, "llm_authentication_failed"),
        (RuntimeError, "llm_unavailable"),
    ],
)
@override_settings(LLM_MODEL="gemini/gemini-test", GEMINI_API_KEY="test-key")
def test_litellm_exceptions_are_mapped_without_sensitive_text(
    monkeypatch, exception_type, expected
):
    def fail(**kwargs):
        raise exception_type("provider URL contained a secret")

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=fail))
    with pytest.raises(AgentUnavailable) as error:
        LiteLLMGateway().complete([], [], timeout=1)
    assert error.value.code == expected
    assert "secret" not in str(error.value)


@override_settings(LLM_MODEL="gemini/gemini-test", GEMINI_API_KEY="test-key")
def test_litellm_logs_safe_upstream_class_and_status_without_exception_text(monkeypatch, caplog):
    class UpstreamServiceError(Exception):
        status_code = 503

    def fail(**kwargs):
        raise UpstreamServiceError("response body contained a secret key")

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=fail))
    with pytest.raises(AgentUnavailable) as error:
        LiteLLMGateway().complete([], [], timeout=1)

    assert error.value.code == "llm_upstream_unavailable"
    record = next(
        record for record in caplog.records if record.message == "llm_provider_request_failed"
    )
    assert record.provider_exception == "UpstreamServiceError"
    assert record.provider_http_status == 503
    assert "secret" not in caplog.text


@pytest.mark.parametrize(
    ("upstream_code", "expected"),
    [
        ("tool_use_failed", "tool_use_failed"),
        ("private credential", None),
    ],
)
def test_groq_diagnostic_keeps_only_allowed_error_metadata(monkeypatch, upstream_code, expected):
    class BadRequestError(Exception):
        status_code = 400
        body = {"error": {"code": upstream_code, "failed_generation": "private credential"}}

    def fail(**kwargs):
        raise BadRequestError("private credential")

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=fail))
    with pytest.raises(AgentUnavailable) as error:
        LiteLLMGateway().complete([{"role": "tool"}], [], timeout=2)
    assert error.value.diagnostic == {
        "provider_exception": "BadRequestError",
        "provider_http_status": 400,
        "provider_error_code": expected,
        "request_stage": "tool_followup",
    }


@override_settings(
    LLM_MODEL="vertex_ai/gemini-test",
    GOOGLE_APPLICATION_CREDENTIALS="",
    GOOGLE_CLOUD_PROJECT="",
    GOOGLE_CLOUD_LOCATION="",
)
def test_vertex_configuration_requires_adc_or_project_and_location():
    assert configuration_status() == "unavailable"
    with override_settings(
        GOOGLE_CLOUD_PROJECT="demo-project", GOOGLE_CLOUD_LOCATION="us-central1"
    ):
        assert configuration_status() == "available"


@override_settings(LLM_MODEL="unsupported/model", GEMINI_API_KEY="test-key")
def test_factory_rejects_unsupported_or_unconfigured_models():
    assert configuration_status() == "unavailable"
    with pytest.raises(AgentUnavailable) as error:
        build_llm_gateway()
    assert error.value.code == "llm_not_configured"


@override_settings(LLM_MODEL="groq/openai/gpt-oss-120b", GROQ_API_KEY="groq-test-key")
def test_groq_configuration_and_api_key_are_selected(monkeypatch):
    captured = {}

    def completion(**kwargs):
        captured.update(kwargs)
        return response()

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=completion))
    assert configuration_status() == "available"
    LiteLLMGateway().complete([], [], timeout=2)
    assert captured["model"] == "groq/openai/gpt-oss-120b"
    assert captured["api_key"] == "groq-test-key"


@override_settings(LLM_MODEL="groq/openai/gpt-oss-120b", GROQ_API_KEY="")
def test_groq_factory_fails_explicitly_without_credential():
    assert configuration_status() == "unavailable"
    with pytest.raises(AgentUnavailable) as error:
        build_llm_gateway()
    assert error.value.code == "llm_not_configured"
