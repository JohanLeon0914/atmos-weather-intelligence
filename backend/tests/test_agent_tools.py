from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.test import override_settings
from pydantic import ValidationError

from agents.repository import ToolDataError, WeatherQueryRepository
from agents.schemas import CompareArgs, ConsultarClimaArgs, StatisticArgs
from agents.tools import ToolRegistry
from weather.models import City, WeatherData


@pytest.fixture
def agent_cities(db):
    bogota = City.objects.get(normalized_name="bogota", country_code="CO")
    london = City.objects.get(normalized_name="london", country_code="GB")
    return bogota, london


def observation(city, *, temperature, humidity, wind, provider="demo", hours=0):
    return WeatherData.objects.create(
        city=city,
        temperature_c=Decimal(temperature),
        humidity_percent=humidity,
        wind_speed_mps=Decimal(wind),
        timestamp=datetime.now(UTC).replace(microsecond=0) - timedelta(hours=hours),
        provider=provider,
        provider_observation_id=f"agent-{provider}-{city.id}-{hours}-{temperature}",
    )


def test_tool_schemas_reject_extra_metrics_and_invalid_ranges():
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        StatisticArgs.model_validate(
            {
                "city_name": "Bogota",
                "metric": "rain",
                "operation": "average",
                "from_timestamp": now.isoformat(),
                "to_timestamp": now.isoformat(),
                "arbitrary_sql": "select 1",
            }
        )
    with pytest.raises(ValidationError):
        CompareArgs.model_validate(
            {
                "city_1": "Bogota",
                "city_2": "London",
                "metric": "humidity_percent",
                "operation": "average",
                "from_timestamp": now.isoformat(),
                "to_timestamp": (now + timedelta(days=32)).isoformat(),
            }
        )
    with pytest.raises(ValidationError):
        ConsultarClimaArgs.model_validate({"city_id": "not-a-uuid"})
    with pytest.raises(ValidationError):
        ConsultarClimaArgs.model_validate({"city_name": "Bogota", "from_timestamp": now})
    with pytest.raises(ValidationError):
        ConsultarClimaArgs.model_validate(
            {
                "city_name": "Bogota",
                "country_code": "CO",
                "from_timestamp": now.isoformat(),
                "to_timestamp": (now - timedelta(seconds=1)).isoformat(),
            }
        )
    with pytest.raises(ValidationError):
        StatisticArgs.model_validate(
            {
                "city_id": "00000000-0000-0000-0000-000000000001",
                "metric": "temperature_c",
                "operation": "average",
                "from_timestamp": "2026-11-01T00:00:00",
                "to_timestamp": "2026-11-02T00:00:00",
            }
        )


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_statistics_use_database_aggregates_and_synthetic_evidence(agent_cities):
    bogota, _ = agent_cities
    first = observation(bogota, temperature="10.00", humidity=50, wind="1.00", hours=1)
    observation(bogota, temperature="20.00", humidity=70, wind="3.00")
    start = datetime.now(UTC) - timedelta(days=1)
    end = datetime.now(UTC) + timedelta(minutes=1)
    registry = ToolRegistry()
    args = {
        "city_id": str(bogota.id),
        "metric": "temperature_c",
        "operation": "average",
        "from_timestamp": start.isoformat(),
        "to_timestamp": end.isoformat(),
    }
    normalized, result, _ = registry.execute("calcular_estadistica", args)
    assert normalized["city_id"] == str(bogota.id)
    assert result["status"] == "ok"
    assert result["data"]["value"] == "15.00"
    assert result["data"]["unit"] == "°C"
    assert result["data"]["evidence"]["synthetic"] is True
    assert first.id in result["data"]["evidence"]["observation_ids"]


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_statistics_empty_is_no_data_not_zero(agent_cities):
    bogota, _ = agent_cities
    result = ToolRegistry().execute(
        "calcular_estadistica",
        {
            "city_id": str(bogota.id),
            "metric": "temperature_c",
            "operation": "maximum",
            "from_timestamp": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
            "to_timestamp": datetime.now(UTC).isoformat(),
        },
    )[1]
    assert result["status"] == "no_data"
    assert result["data"]["value"] is None
    assert result["data"]["observation_count"] == 0


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="openweather")
def test_tool_provider_isolation_never_returns_demo_rows(agent_cities):
    bogota, _ = agent_cities
    demo = observation(bogota, temperature="18.00", humidity=60, wind="2.00", provider="demo")
    observation(bogota, temperature="12.00", humidity=55, wind="1.00", provider="openweather")
    result = WeatherQueryRepository().history(bogota, limit=20)
    assert result["observation_count"] == 1
    assert result["observations"][0]["provider"] == "openweather"
    assert demo.id not in result["evidence"]["observation_ids"]
    assert result["evidence"]["synthetic"] is False


@pytest.mark.django_db
def test_city_name_ambiguity_requires_country_selection(agent_cities):
    bogota, _ = agent_cities
    City.objects.create(
        name="Bogota",
        country_code="US",
        latitude="40.730610",
        longitude="-73.935242",
        provider="demo",
    )
    with pytest.raises(ToolDataError) as error:
        WeatherQueryRepository.resolve_city(city_name="Bogotá")
    assert error.value.code == "ambiguous_city"
    assert {candidate["country_code"] for candidate in error.value.candidates} == {"CO", "US"}
    assert (
        WeatherQueryRepository.resolve_city(city_name="Bogota", country_code="CO").id == bogota.id
    )


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_history_tool_returns_bounded_rows_and_ids(agent_cities):
    bogota, _ = agent_cities
    row = observation(bogota, temperature="12.30", humidity=44, wind="3.20")
    normalized, result, _ = ToolRegistry().execute(
        "consultar_clima",
        {
            "city_name": "Bogotá",
            "limit": 5,
            "order": "asc",
        },
    )
    assert normalized["country_code"] == "CO"
    assert result["status"] == "ok"
    assert result["data"]["observations"][0]["observation_id"] == row.id
    assert result["data"]["observation_count"] == 1


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_city_comparison_returns_deterministic_difference(agent_cities):
    bogota, london = agent_cities
    observation(bogota, temperature="20.00", humidity=50, wind="2.00")
    observation(london, temperature="11.25", humidity=70, wind="4.00")
    now = datetime.now(UTC)
    normalized, result, _ = ToolRegistry().execute(
        "comparar_ciudades",
        {
            "city_1": "Bogota",
            "city_2": "London",
            "metric": "temperature_c",
            "operation": "average",
            "from_timestamp": (now - timedelta(days=1)).isoformat(),
            "to_timestamp": (now + timedelta(minutes=1)).isoformat(),
        },
    )
    assert normalized["country_code_1"] == "CO"
    assert normalized["country_code_2"] == "GB"
    assert result["status"] == "ok"
    assert result["data"]["difference_city_1_minus_city_2"] == "8.75"
    assert result["data"]["evidence"]["synthetic"] is True


def test_registry_has_only_three_authorized_tools():
    registry = ToolRegistry()
    assert {item["function"]["name"] for item in registry.definitions()} == {
        "consultar_clima",
        "calcular_estadistica",
        "comparar_ciudades",
    }
    assert registry.execute("run_sql", {"sql": "select 1"})[1]["code"] == "unknown_tool"


@pytest.mark.django_db
def test_tool_registry_returns_structured_ambiguity_invalid_args_and_safe_failure(agent_cities):
    bogota, _ = agent_cities
    City.objects.create(
        name="Bogota",
        country_code="US",
        latitude="40.730610",
        longitude="-73.935242",
        provider="demo",
    )
    registry = ToolRegistry()
    normalized, ambiguous, _ = registry.execute("consultar_clima", {"city_name": "Bogota"})
    assert "country_code" not in normalized
    assert ambiguous["status"] == "clarification_required"
    assert {city["country_code"] for city in ambiguous["candidates"]} == {"CO", "US"}
    explicit, result, _ = registry.execute(
        "consultar_clima", {"city_name": "Bogota", "country_code": "us"}
    )
    assert explicit["country_code"] == "US"
    assert result["data"]["city"]["country_code"] == "US"
    invalid = registry.execute(
        "calcular_estadistica", {"city_id": str(bogota.id), "sql": "select 1"}
    )[1]
    assert invalid["code"] == "invalid_arguments"

    class BrokenRepository:
        def resolve_city(self, **kwargs):
            raise RuntimeError("sensitive database/provider details")

    failed = ToolRegistry(repository=BrokenRepository()).execute(
        "consultar_clima", {"city_name": "Bogota", "country_code": "CO"}
    )[1]
    assert failed == {
        "status": "error",
        "code": "tool_unavailable",
        "message": "Weather data could not be queried.",
        "data": {},
        "candidates": [],
    }


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_minimum_and_maximum_return_exact_extremum_evidence(agent_cities):
    bogota, _ = agent_cities
    low = observation(bogota, temperature="4.20", humidity=10, wind="0.50", hours=1)
    high = observation(bogota, temperature="18.20", humidity=90, wind="5.50")
    start = datetime.now(UTC) - timedelta(days=1)
    end = datetime.now(UTC) + timedelta(minutes=1)
    repository = WeatherQueryRepository()
    minimum = repository.statistic(
        bogota, metric="temperature_c", operation="minimum", start=start, end=end
    )
    maximum = repository.statistic(
        bogota, metric="humidity_percent", operation="maximum", start=start, end=end
    )
    assert minimum["value"] == "4.20"
    assert minimum["evidence"]["observation_ids"] == [low.id]
    assert maximum["value"] == "90.00"
    assert maximum["evidence"]["observation_ids"] == [high.id]


@pytest.mark.django_db
@override_settings(WEATHER_PROVIDER="demo")
def test_comparison_reports_missing_city_data_without_difference(agent_cities):
    bogota, london = agent_cities
    observation(bogota, temperature="10.00", humidity=45, wind="1.00")
    now = datetime.now(UTC)
    result = WeatherQueryRepository().compare(
        [bogota, london],
        metric="temperature_c",
        operation="average",
        start=now - timedelta(days=1),
        end=now + timedelta(minutes=1),
    )
    assert result["status"] == "no_data"
    assert result["cities"][0]["status"] == "ok"
    assert result["cities"][1]["status"] == "no_data"
    assert result["difference_city_1_minus_city_2"] is None


@pytest.mark.django_db
def test_repository_can_isolate_evaluation_provenance(agent_cities):
    bogota, _ = agent_cities
    observation(bogota, temperature="7.00", humidity=55, wind="2.00", provider="evaluation")
    observation(bogota, temperature="27.00", humidity=85, wind="8.00", provider="demo")
    repository = WeatherQueryRepository(provider="evaluation", synthetic=True)
    result = repository.history(bogota, limit=10)
    assert result["observation_count"] == 1
    assert result["observations"][0]["temperature_c"] == "7.00"
    assert result["evidence"]["provider"] == "evaluation"
    assert result["evidence"]["synthetic"] is True
