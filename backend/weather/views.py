import csv

from django.conf import settings
from django.db.models import Avg
from django.db.models.functions import TruncHour
from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from weather.city_discovery import CityDiscoveryService
from weather.coordination import (
    CoordinationUnavailable,
    MonitoringLeaseStore,
    MonitoringLimitExceeded,
)
from weather.exceptions import WeatherAPIError
from weather.models import City, WeatherData
from weather.pagination import WeatherPagination
from weather.serializers import (
    CityResolveSerializer,
    DashboardQuerySerializer,
    HistoryQuerySerializer,
    MonitorSerializer,
    RefreshSerializer,
)
from weather.services import WeatherIngestionService, city_dict, observation_dict, result_dict
from weather.throttling import ResilientScopedRateThrottle


def validated(serializer):
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def get_cities(ids):
    found = {city.id: city for city in City.objects.filter(id__in=ids)}
    missing = [str(city_id) for city_id in ids if city_id not in found]
    if missing:
        raise WeatherAPIError(
            "not_found",
            "One or more cities were not found.",
            status_code=404,
            details={"city_ids": missing},
        )
    return [found[city_id] for city_id in ids]


class CitiesView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = (
            "weather_city_search" if self.request.query_params.get("search") else "weather_read"
        )
        return super().get_throttles()

    def get(self, request):
        search = request.query_params.get("search", "").strip()
        country = request.query_params.get("country_code", "").strip().upper()
        if search and not 2 <= len(search) <= 100:
            raise WeatherAPIError(
                "invalid_parameter", "Search must contain between 2 and 100 characters."
            )
        if country and (len(country) != 2 or not country.isascii() or not country.isalpha()):
            raise WeatherAPIError("invalid_parameter", "Country code must be two letters.")
        query = City.objects.all()
        candidates = []
        geocoding_status = "local_only"
        if search:
            query, candidates, geocoding_status = CityDiscoveryService().search(search, country)
        elif country:
            query = query.filter(country_code=country)
        paginator = WeatherPagination()
        page = paginator.paginate_queryset(query, request)
        response = paginator.get_paginated_response([city_dict(city) for city in page])
        response.data["candidates"] = candidates
        response.data["geocoding_status"] = geocoding_status
        return response


class CityResolveView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "weather_city_search"

    def post(self, request):
        data = validated(CityResolveSerializer(data=request.data))
        city, created = CityDiscoveryService().resolve(data["candidate_token"])
        return Response(
            {"city": city_dict(city), "created": created},
            status=201 if created else 200,
        )


class WeatherHistoryView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "weather_read"

    def get(self, request):
        params = request.query_params.copy()
        if "from" in params:
            params["from_time"] = params["from"]
        data = validated(HistoryQuerySerializer(data=params))
        city = get_cities([data["city_id"]])[0]
        ordering = ("timestamp", "id") if data["ordering"] == "timestamp" else ("-timestamp", "-id")
        query = (
            WeatherData.objects.filter(
                city=city,
                provider=settings.WEATHER_PROVIDER,
                timestamp__gte=data["from"],
                timestamp__lte=data["to"],
            )
            .select_related("city")
            .order_by(*ordering)
        )
        paginator = WeatherPagination()
        paginator.page_size = data["page_size"]
        page = paginator.paginate_queryset(query, request)
        return paginator.get_paginated_response([observation_dict(item) for item in page])


class DashboardView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "weather_read"

    def get(self, request):
        params = {
            "city_id": request.query_params.getlist("city_id"),
            "from_time": request.query_params.get("from"),
            "to": request.query_params.get("to"),
            "interval": request.query_params.get("interval", "raw"),
        }
        data = validated(
            DashboardQuerySerializer(
                data={key: value for key, value in params.items() if value not in (None, "")}
            )
        )
        cities = get_cities(data["city_id"])
        results = {
            result.observation.city_id: result
            for result in (WeatherIngestionService().get_current(city) for city in cities)
        }
        base = WeatherData.objects.filter(
            city_id__in=data["city_id"],
            provider=settings.WEATHER_PROVIDER,
            timestamp__gte=data["from"],
            timestamp__lte=data["to"],
        )
        series = {city.id: [] for city in cities}
        if data["interval"] == "hour":
            rows = (
                base.annotate(bucket=TruncHour("timestamp"))
                .values("city_id", "bucket")
                .annotate(
                    temperature_c=Avg("temperature_c"),
                    humidity_percent=Avg("humidity_percent"),
                    wind_speed_mps=Avg("wind_speed_mps"),
                )
                .order_by("bucket", "city_id")[:1001]
            )
            rows = list(rows)
            if len(rows) > 1000:
                raise WeatherAPIError(
                    "range_limit_exceeded",
                    "The selected range contains more than 1,000 dashboard points.",
                )
            for row in rows:
                series[row["city_id"]].append(
                    {
                        "timestamp": row["bucket"],
                        "temperature_c": round(row["temperature_c"], 2),
                        "humidity_percent": round(row["humidity_percent"], 2),
                        "wind_speed_mps": round(row["wind_speed_mps"], 2),
                    }
                )
        else:
            rows = base.values(
                "id", "city_id", "timestamp", "temperature_c", "humidity_percent", "wind_speed_mps"
            ).order_by("timestamp", "id")[:1001]
            if len(rows) > 1000:
                raise WeatherAPIError(
                    "range_limit_exceeded",
                    "The selected range contains more than 1,000 dashboard points.",
                )
            for row in rows:
                series[row["city_id"]].append(
                    {
                        "observation_id": row["id"],
                        "timestamp": row["timestamp"],
                        "temperature_c": row["temperature_c"],
                        "humidity_percent": row["humidity_percent"],
                        "wind_speed_mps": row["wind_speed_mps"],
                    }
                )
        payload = []
        for city in cities:
            current = results[city.id]
            payload.append(
                {
                    "city": city_dict(city),
                    "latest": observation_dict(current.observation),
                    "freshness": current.freshness(),
                    "series": series[city.id],
                }
            )
        response = Response({"generated_at": timezone.now(), "cities": payload})
        response["Cache-Control"] = "private, no-store"
        return response


class RefreshView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "weather_refresh"

    def post(self, request):
        data = validated(RefreshSerializer(data=request.data))
        cities = get_cities(data["city_ids"])
        service = WeatherIngestionService()
        lease_store = MonitoringLeaseStore()
        leases = []
        for city in cities:
            try:
                expires_at = lease_store.activate(city.id, service.provider.name)
                leases.append({"city_id": city.id, "status": "active", "expires_at": expires_at})
            except CoordinationUnavailable:
                leases.append({"city_id": city.id, "status": "unavailable"})
            except MonitoringLimitExceeded:
                leases.append({"city_id": city.id, "status": "limit_reached"})
        return Response(
            {
                "results": [
                    result_dict(service.get_current(city, force_refresh=True)) for city in cities
                ],
                "monitoring": leases,
            }
        )


class MonitorView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "weather_refresh"

    def post(self, request):
        data = validated(MonitorSerializer(data=request.data))
        cities = get_cities(data["city_ids"])
        provider = WeatherIngestionService().provider.name
        store = MonitoringLeaseStore()
        leases = []
        try:
            for city in cities:
                leases.append(
                    {
                        "city_id": city.id,
                        "provider": provider,
                        "expires_at": store.activate(city.id, provider),
                    }
                )
        except CoordinationUnavailable as exc:
            raise WeatherAPIError(
                "dependency_unavailable",
                "Monitoring is temporarily unavailable.",
                status_code=503,
            ) from exc
        except MonitoringLimitExceeded as exc:
            raise WeatherAPIError(
                "monitoring_limit_exceeded",
                "The monitored-city limit has been reached.",
                status_code=409,
                details={"maximum_cities": settings.MAX_MONITORED_CITIES},
            ) from exc
        return Response({"leases": leases, "lease_seconds": settings.MONITORED_CITY_LEASE_SECONDS})


class Echo:
    def write(self, value):
        return value


def csv_safe(value):
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


class ExportView(APIView):
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "weather_export"

    def get(self, request):
        if not request.query_params.get("from") or not request.query_params.get("to"):
            raise WeatherAPIError(
                "invalid_parameter", "Both 'from' and 'to' are required for export."
            )
        params = request.query_params.copy()
        params["from_time"] = params["from"]
        serializer = HistoryQuerySerializer(
            data=params, context={"max_days": settings.MAX_CSV_EXPORT_RANGE_DAYS}
        )
        data = validated(serializer)
        city = get_cities([data["city_id"]])[0]
        ordering = ("timestamp", "id") if data["ordering"] == "timestamp" else ("-timestamp", "-id")
        query = (
            WeatherData.objects.filter(
                city=city,
                provider=settings.WEATHER_PROVIDER,
                timestamp__range=(data["from"], data["to"]),
            )
            .select_related("city")
            .order_by(*ordering)
        )
        count = query.count()
        if count > settings.MAX_CSV_EXPORT_ROWS:
            raise WeatherAPIError(
                "export_row_limit_exceeded",
                "The export exceeds the configured row limit.",
                details={"maximum_rows": settings.MAX_CSV_EXPORT_ROWS},
            )
        writer = csv.writer(Echo(), lineterminator="\n")
        headers = [
            "observation_id",
            "city_id",
            "city_name",
            "country_code",
            "temperature_c",
            "humidity_percent",
            "wind_speed_mps",
            "observation_timestamp",
            "ingested_at",
            "provider",
        ]

        def rows():
            yield writer.writerow(headers)
            for item in query.iterator(chunk_size=1000):
                yield writer.writerow(
                    [
                        csv_safe(item.id),
                        csv_safe(item.city_id),
                        csv_safe(item.city.name),
                        csv_safe(item.city.country_code),
                        csv_safe(item.temperature_c),
                        csv_safe(item.humidity_percent),
                        csv_safe(item.wind_speed_mps),
                        csv_safe(item.timestamp.isoformat()),
                        csv_safe(item.ingested_at.isoformat()),
                        csv_safe(item.provider),
                    ]
                )

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="atmos-{city.country_code.lower()}-{city.id}.csv"'
        )
        return response
