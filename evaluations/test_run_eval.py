import json
import sys
import time
import uuid
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from run_eval import DATASET, BudgetedGateway, create_isolated_dataset, run_case

from agents.llm import AgentUnavailable, LiteLLMGateway
from weather.models import WeatherData


def test_live_budget_waits_for_token_reset_and_stops_at_daily_request_limit(monkeypatch):
    monkeypatch.setattr(
        "run_eval.quota_encoding", lambda: SimpleNamespace(encode_ordinary=lambda _: [1, 2, 3])
    )
    gateway = BudgetedGateway(None, 10, interval_seconds=12)
    gateway.quota_headers.append(
        {
            "monotonic": time.monotonic(),
            "headers": {
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "1",
                "x-ratelimit-reset-tokens": "4.5s",
                "x-ratelimit-remaining-requests": "1",
            },
        }
    )
    delay, tokens = gateway.quota_delay([{"role": "system", "content": "probe"}], [])
    assert 4 < delay <= 5.5
    assert tokens > 1
    gateway.quota_headers[-1]["headers"]["x-ratelimit-remaining-requests"] = "0"
    with pytest.raises(AgentUnavailable, match="provider_daily_request_budget_exhausted"):
        gateway.quota_delay([], [])


@pytest.mark.django_db
def test_live_path_with_mocked_transport_queries_only_its_synthetic_fixtures(monkeypatch, settings):
    settings.WEATHER_PROVIDER = "openweather"
    settings.LLM_MODEL = "groq/openai/gpt-oss-120b"
    token = uuid.uuid4().hex
    cities, _, _ = create_isolated_dataset(token)
    city = cities["bogota"]
    case = DATASET["cases"][1]
    WeatherData.objects.create(
        city_id=city["id"],
        timestamp=DATASET["fixture_observations"][0]["timestamp"],
        temperature_c=35,
        humidity_percent=50,
        wind_speed_mps=2,
        provider="openweather",
    )
    requests = []

    def completion(**kwargs):
        requests.append(kwargs)
        assert django_settings.WEATHER_PROVIDER == "openweather"
        if len(requests) == 1:
            assert city["name"] in kwargs["messages"][-1]["content"]
            assert DATASET["reference_time"] in kwargs["messages"][0]["content"]
            args = {**case["calls"][0]["arguments"], "city_name": city["name"]}
            calls = [
                SimpleNamespace(
                    id="call-fixture",
                    function=SimpleNamespace(
                        name="calcular_estadistica", arguments=json.dumps(args)
                    ),
                )
            ]
        else:
            assistant, tool = kwargs["messages"][-2:]
            assert assistant["tool_calls"][0]["id"] == tool["tool_call_id"]
            data = json.loads(tool["content"])["data"]
            assert data["observation_count"] == 2
            assert data["evidence"]["provider"] == "evaluation"
            assert data["evidence"]["synthetic"] is True
            calls = []
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=calls))]
        )

    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=completion))
    score = run_case(
        case,
        token,
        cities,
        "live",
        BudgetedGateway(LiteLLMGateway(), 3),
        time.monotonic() + 10,
        8,
        DATASET["reference_time"],
    )
    assert len(requests) == 2
    assert score["passed"], score
    assert score["actual_values"] == ["15.00"]
