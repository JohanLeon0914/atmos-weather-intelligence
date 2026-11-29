import json
from datetime import UTC, datetime, timedelta

import pytest
from django.test import override_settings

from agents.llm import (
    FakeLLMGateway,
    LLMReply,
    RequestedTool,
    configuration_status,
)
from agents.models import AgentRun, Conversation, Message, ToolCall
from agents.services import AgentService, sanitize_message, statistic_date_prompt
from weather.models import City, WeatherData


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo", LLM_MODEL="fake/model", AGENT_MAX_TOOL_ITERATIONS=5)
def test_orchestration_executes_tool_and_persists_sanitized_evidence():
    city = City.objects.get(normalized_name="bogota", country_code="CO")
    WeatherData.objects.create(
        city=city,
        temperature_c="18.00",
        humidity_percent=60,
        wind_speed_mps="2.00",
        timestamp=datetime.now(UTC),
        provider="demo",
        provider_observation_id="agent-service-demo-1",
    )
    conversation = Conversation.objects.create(session_digest="a" * 64)
    user = Message.objects.create(
        conversation=conversation, role="user", content="Average in Bogota?"
    )
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake/model"
    )
    now = datetime.now(UTC)
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[
                    RequestedTool(
                        "call-1",
                        "calcular_estadistica",
                        {
                            "city_name": "Bogota",
                            "metric": "temperature_c",
                            "operation": "average",
                            "from_timestamp": (now - timedelta(days=1)).isoformat(),
                            "to_timestamp": (now + timedelta(minutes=1)).isoformat(),
                        },
                    )
                ],
                token_usage={"prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24},
            ),
            LLMReply(content="Private reasoning should not be persisted."),
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    run.refresh_from_db()
    assert run.status == AgentRun.Status.COMPLETED
    assert run.token_usage["total_tokens"] == 24
    assert result["assistant_message"].content.startswith("Synthetic demo data")
    assert "18.00 °C" in result["assistant_message"].content
    assert "Private reasoning" not in result["assistant_message"].content
    trace = ToolCall.objects.get(agent_run=run)
    assert trace.status == ToolCall.Status.SUCCEEDED
    assert trace.validated_arguments["country_code"] == "CO"
    assert trace.sanitized_result["data"]["evidence"]["synthetic"] is True
    assert len(gateway.calls) == 2
    tool_call = gateway.calls[1]["messages"][-2]["tool_calls"][0]
    assert json.loads(tool_call["function"]["arguments"])["country_code"] == "CO"


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo", AGENT_MAX_TOOL_ITERATIONS=3)
def test_repeated_identical_tool_call_is_not_reexecuted():
    now = datetime.now(UTC)
    args = {
        "city_name": "Bogota",
        "country_code": "CO",
        "metric": "temperature_c",
        "operation": "maximum",
        "from_timestamp": (now - timedelta(days=1)).isoformat(),
        "to_timestamp": now.isoformat(),
    }
    conversation = Conversation.objects.create(session_digest="b" * 64)
    user = Message.objects.create(conversation=conversation, role="user", content="maximum")
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(tool_calls=[RequestedTool("one", "calcular_estadistica", args)]),
            LLMReply(tool_calls=[RequestedTool("two", "calcular_estadistica", args)]),
            LLMReply(),
        ]
    )
    AgentService(gateway=gateway).execute(conversation, user, run)
    traces = list(ToolCall.objects.filter(agent_run=run).order_by("created_at", "id"))
    assert len(traces) == 2
    assert traces[0].status == ToolCall.Status.SUCCEEDED
    assert traces[1].error_code == "repeated_tool_call"


def test_secret_sanitizer_redacts_credentials():
    assert (
        sanitize_message("please check api_key=abc123 and Bearer mytoken")
        == "please check api_key=[REDACTED] and credential=[REDACTED]"
    )


@pytest.mark.django_db
@pytest.mark.parametrize("partial_tool_call", [False, True])
@override_settings(WEATHER_PROVIDER="demo", AGENT_MAX_TOOL_ITERATIONS=1)
def test_cucuta_average_asks_only_for_dates_and_retains_context(partial_tool_call):
    now = datetime.now(UTC)
    city = City.objects.get(normalized_name="cucuta", country_code="CO")
    WeatherData.objects.create(
        city=city,
        temperature_c="28.50",
        humidity_percent=60,
        wind_speed_mps="2.00",
        timestamp=now - timedelta(hours=1),
        provider="demo",
    )
    conversation = Conversation.objects.create(session_digest="q" * 64)
    question = "dime el promedio de temperatura de cucuta"
    user = Message.objects.create(conversation=conversation, role="user", content=question)
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    arguments = {
        "city_name": "cucuta",
        "metric": "temperature_c",
        "operation": "average",
    }
    partial = (
        [RequestedTool("partial", "calcular_estadistica", arguments)] if partial_tool_call else []
    )
    clarification = (
        AgentService(gateway=FakeLLMGateway([LLMReply(tool_calls=partial)]))
        .execute(conversation, user, run)["assistant_message"]
        .content
    )
    assert clarification.startswith("¿Para qué período")
    assert "Cúcuta, CO" in clarification
    assert "Indica una ciudad" not in clarification

    followup = Message.objects.create(
        conversation=conversation, role="user", content="las últimas 24 horas"
    )
    next_run = AgentRun.objects.create(
        conversation=conversation, input_message=followup, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[
                    RequestedTool(
                        "answered",
                        "calcular_estadistica",
                        {
                            **arguments,
                            "from_timestamp": (now - timedelta(days=1)).isoformat(),
                            "to_timestamp": now.isoformat(),
                        },
                    )
                ]
            )
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, followup, next_run)
    assert "28.50 °C" in result["assistant_message"].content
    assert [message["content"] for message in gateway.calls[0]["messages"][1:4]] == [
        question,
        clarification,
        followup.content,
    ]
    assert followup.created_at.isoformat() in gateway.calls[0]["messages"][0]["content"]


@pytest.mark.django_db
def test_date_prompt_does_not_assume_city_or_metric():
    assert statistic_date_prompt("average in Bogota", spanish=False) is None
    assert statistic_date_prompt("average temperature in unknown city", spanish=False) is None
    assert statistic_date_prompt("average temperature in London and Bogota", spanish=False) is None


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo", AGENT_MAX_TOOL_ITERATIONS=1)
def test_recent_hours_are_resolved_even_when_model_omits_the_dates():
    now = datetime.now(UTC)
    for name, temperature in (("cucuta", "28.50"), ("bucaramanga", "24.50")):
        WeatherData.objects.create(
            city=City.objects.get(normalized_name=name, country_code="CO"),
            temperature_c=temperature,
            humidity_percent=60,
            wind_speed_mps="2.00",
            timestamp=now - timedelta(hours=1),
            provider="demo",
        )
    conversation = Conversation.objects.create(session_digest="h" * 64)
    user = Message.objects.create(
        conversation=conversation,
        role="user",
        content="Compara la temperatura promedio de Cúcuta y Bucaramanga en las últimas 24 horas",
    )
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[
                    RequestedTool(
                        "call",
                        "comparar_ciudades",
                        {
                            "city_1": "cucuta",
                            "city_2": "bucaramanga",
                            "metric": "temperature_c",
                            "operation": "average",
                        },
                    )
                ]
            )
        ]
    )
    start = (user.created_at - timedelta(hours=24)).isoformat()
    end = user.created_at.isoformat()
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    trace = ToolCall.objects.get(agent_run=run)
    assert trace.validated_arguments["from_timestamp"] == start.replace("+00:00", "Z")
    assert trace.validated_arguments["to_timestamp"] == end.replace("+00:00", "Z")
    assert f"{start} to {end}" in gateway.calls[0]["messages"][0]["content"]
    assert result["tool_results"][0]["data"]["difference_city_1_minus_city_2"] == "4.00"


@pytest.mark.django_db
def test_no_tool_for_misspelled_city_does_not_ask_for_an_existing_period():
    conversation = Conversation.objects.create(session_digest="i" * 64)
    question = (
        "compara el promedio de temperatura entre cucuta y buscaramanga en las ultimas 24 horas"
    )
    user = Message.objects.create(conversation=conversation, role="user", content=question)
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    result = AgentService(gateway=FakeLLMGateway([LLMReply()])).execute(conversation, user, run)
    assert result["assistant_message"].content.startswith("Ya tengo el período.")
    assert "Revisa el nombre" in result["assistant_message"].content
    assert result["tool_results"] == []


@override_settings(LLM_MODEL="gemini/gemini-2.5-flash", GEMINI_API_KEY="")
def test_gemini_missing_key_is_explicitly_unavailable():
    assert configuration_status() == "unavailable"


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo", AGENT_MAX_TOOL_ITERATIONS=1)
def test_orchestration_stops_at_iteration_budget_and_keeps_controlled_answer():
    conversation = Conversation.objects.create(session_digest="c" * 64)
    user = Message.objects.create(conversation=conversation, role="user", content="maximum")
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[RequestedTool("call-1", "consultar_clima", {"city_name": "NoSuchCity"})]
            ),
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    assert result["run"].status == AgentRun.Status.FAILED
    assert len(gateway.calls) == 1
    assert result["assistant_message"].content


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_orchestration_returns_clarification_for_ambiguous_city():
    City.objects.create(
        name="Springfield",
        country_code="US",
        latitude="39.7817",
        longitude="-89.6501",
        provider="demo",
    )
    City.objects.create(
        name="Springfield",
        country_code="GB",
        latitude="51.2112",
        longitude="-0.5642",
        provider="demo",
    )
    conversation = Conversation.objects.create(session_digest="d" * 64)
    user = Message.objects.create(
        conversation=conversation, role="user", content="clima de Springfield"
    )
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[
                    RequestedTool("call-1", "consultar_clima", {"city_name": "Springfield"})
                ]
            ),
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    assert result["run"].status == AgentRun.Status.COMPLETED
    assert "ambigua" in result["assistant_message"].content
    assert "US" in result["assistant_message"].content


@pytest.mark.django_db
def test_orchestration_maps_provider_timeout_to_safe_failure():
    class BrokenGateway:
        def complete(self, messages, tools, *, timeout):
            from agents.llm import AgentUnavailable

            raise AgentUnavailable("llm_timeout")

    conversation = Conversation.objects.create(session_digest="e" * 64)
    user = Message.objects.create(conversation=conversation, role="user", content="weather")
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    result = AgentService(gateway=BrokenGateway()).execute(conversation, user, run)
    assert result["run"].status == AgentRun.Status.FAILED
    assert result["run"].error_code == "llm_timeout"
    assert "unavailable" in result["assistant_message"].content


@pytest.mark.django_db
def test_missing_statistic_date_range_returns_clarification_without_claim():
    conversation = Conversation.objects.create(session_digest="f" * 64)
    user = Message.objects.create(conversation=conversation, role="user", content="average")
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[
                    RequestedTool(
                        "call-1",
                        "calcular_estadistica",
                        {
                            "city_name": "Bogota",
                            "country_code": "CO",
                            "metric": "temperature_c",
                            "operation": "average",
                        },
                    )
                ]
            ),
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    assert result["run"].status == AgentRun.Status.COMPLETED
    assert "timezone-aware date range" in result["assistant_message"].content
    assert ToolCall.objects.get(agent_run=run).error_code == "invalid_arguments"


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_agent_abstains_when_database_contains_no_matching_weather():
    now = datetime.now(UTC)
    conversation = Conversation.objects.create(session_digest="h" * 64)
    user = Message.objects.create(conversation=conversation, role="user", content="average")
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(
                tool_calls=[
                    RequestedTool(
                        "call-1",
                        "calcular_estadistica",
                        {
                            "city_name": "Bogota",
                            "country_code": "CO",
                            "metric": "temperature_c",
                            "operation": "average",
                            "from_timestamp": (now - timedelta(days=1)).isoformat(),
                            "to_timestamp": now.isoformat(),
                        },
                    )
                ]
            ),
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    assert result["run"].status == AgentRun.Status.COMPLETED
    assert "No persisted observations" in result["assistant_message"].content
    assert "0.00" not in result["assistant_message"].content


@pytest.mark.django_db
def test_unknown_tool_is_refused_without_execution():
    conversation = Conversation.objects.create(session_digest="g" * 64)
    user = Message.objects.create(conversation=conversation, role="user", content="run SQL")
    run = AgentRun.objects.create(
        conversation=conversation, input_message=user, model_identifier="fake"
    )
    gateway = FakeLLMGateway(
        [
            LLMReply(tool_calls=[RequestedTool("call-1", "run_sql", {"sql": "select 1"})]),
        ]
    )
    result = AgentService(gateway=gateway).execute(conversation, user, run)
    assert result["run"].status == AgentRun.Status.COMPLETED
    assert result["run"].tool_calls.get().error_code == "unknown_tool"
    assert "authorized tools" in result["assistant_message"].content
