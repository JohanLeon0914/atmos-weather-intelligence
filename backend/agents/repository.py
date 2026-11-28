from decimal import Decimal
from uuid import UUID

from django.conf import settings
from django.db.models import Avg, Count, Max, Min

from weather.models import City, WeatherData, normalize_city_name

METRICS = {
    "temperature_c": ("temperature_c", "°C"),
    "humidity_percent": ("humidity_percent", "%"),
    "wind_speed_mps": ("wind_speed_mps", "m/s"),
}
AGGREGATIONS = {"average": Avg, "minimum": Min, "maximum": Max}


class ToolDataError(Exception):
    def __init__(self, code: str, candidates: list[dict] | None = None):
        self.code = code
        self.candidates = candidates or []
        super().__init__(code)


class WeatherQueryRepository:
    """Read-only, configured-provider-scoped database queries for agent tools."""

    def __init__(self, provider: str | None = None, synthetic: bool | None = None):
        self.provider = provider or settings.WEATHER_PROVIDER
        self.synthetic = self.provider == "demo" if synthetic is None else synthetic

    @staticmethod
    def resolve_city(
        *,
        city_id: UUID | None = None,
        city_name: str | None = None,
        country_code: str | None = None,
    ) -> City:
        if city_id:
            city = City.objects.filter(pk=city_id).first()
            if not city:
                raise ToolDataError("city_not_found")
            return city
        query = City.objects.filter(normalized_name=normalize_city_name(city_name or ""))
        if country_code:
            query = query.filter(country_code=country_code)
        candidates = list(query.order_by("name", "country_code", "id")[:6])
        if not candidates:
            raise ToolDataError("city_not_found")
        if len(candidates) > 1:
            raise ToolDataError(
                "ambiguous_city",
                [
                    {"city_id": str(city.id), "name": city.name, "country_code": city.country_code}
                    for city in candidates
                ],
            )
        return candidates[0]

    def observations(self, city: City, *, start=None, end=None):
        query = WeatherData.objects.filter(city=city, provider=self.provider)
        if start is not None:
            query = query.filter(timestamp__gte=start)
        if end is not None:
            query = query.filter(timestamp__lte=end)
        return query

    def history(
        self, city: City, *, start=None, end=None, limit: int = 20, order: str = "desc"
    ) -> dict:
        queryset = self.observations(city, start=start, end=end)
        total = queryset.count()
        direction = "timestamp" if order == "asc" else "-timestamp"
        rows = list(queryset.order_by(direction, "id" if order == "asc" else "-id")[:limit])
        return {
            "status": "ok" if rows else "no_data",
            "city": self.city_dict(city),
            "filters": self.filters(start, end),
            "observation_count": total,
            "returned_count": len(rows),
            "observations": [self.observation_dict(row) for row in rows],
            "evidence": {
                "city_id": str(city.id),
                "observation_count": total,
                "observation_ids": [row.id for row in rows],
                "provider": self.provider,
                "synthetic": self.synthetic,
            },
        }

    def statistic(self, city: City, *, metric: str, operation: str, start, end) -> dict:
        field, unit = METRICS[metric]
        query = self.observations(city, start=start, end=end)
        aggregate = AGGREGATIONS[operation]
        stats = query.aggregate(observation_count=Count("id"), value=aggregate(field))
        raw_value = stats["value"]
        result = {
            "status": "ok" if raw_value is not None else "no_data",
            "city": self.city_dict(city),
            "metric": metric,
            "operation": operation,
            "value": self.round_value(raw_value) if raw_value is not None else None,
            "unit": unit,
            "filters": self.filters(start, end),
            "observation_count": stats["observation_count"],
            "evidence": {
                "city_id": str(city.id),
                "observation_count": stats["observation_count"],
                "provider": self.provider,
                "synthetic": self.synthetic,
            },
        }
        if raw_value is not None:
            if operation == "average":
                result["evidence"]["observation_ids"] = list(
                    query.order_by("timestamp", "id").values_list("id", flat=True)[:5]
                )
                result["evidence"]["evidence_note"] = (
                    "Sample IDs; aggregate includes all matching rows."
                )
            else:
                row = (
                    query.order_by(field if operation == "minimum" else f"-{field}", "id")
                    .only("id", "timestamp")
                    .first()
                )
                result["evidence"]["observation_ids"] = [row.id]
                result["evidence"]["observation_timestamp"] = row.timestamp.isoformat()
        return result

    def compare(self, cities: list[City], *, metric: str, operation: str, start, end) -> dict:
        results = [
            self.statistic(city, metric=metric, operation=operation, start=start, end=end)
            for city in cities
        ]
        has_all = all(item["status"] == "ok" for item in results)
        difference = None
        if has_all:
            difference = self.round_value(
                Decimal(results[0]["value"]) - Decimal(results[1]["value"])
            )
        return {
            "status": "ok" if has_all else "no_data",
            "metric": metric,
            "operation": operation,
            "unit": METRICS[metric][1],
            "filters": self.filters(start, end),
            "cities": results,
            "difference_city_1_minus_city_2": difference,
            "coverage_note": (
                "Descriptive stored-observation statistics; not time-weighted or causal."
            ),
            "evidence": {
                "provider": self.provider,
                "synthetic": self.synthetic,
                "observation_count": sum(item["observation_count"] for item in results),
            },
        }

    @staticmethod
    def round_value(value) -> str:
        from decimal import ROUND_HALF_UP

        return str(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @staticmethod
    def city_dict(city: City) -> dict:
        return {"city_id": str(city.id), "name": city.name, "country_code": city.country_code}

    @staticmethod
    def filters(start, end) -> dict:
        return {
            "from_timestamp": start.isoformat() if start else None,
            "to_timestamp": end.isoformat() if end else None,
        }

    def observation_dict(self, row: WeatherData) -> dict:
        return {
            "observation_id": row.id,
            "timestamp": row.timestamp.isoformat(),
            "temperature_c": str(row.temperature_c),
            "humidity_percent": row.humidity_percent,
            "wind_speed_mps": str(row.wind_speed_mps),
            "provider": row.provider,
            "synthetic": self.synthetic,
        }
