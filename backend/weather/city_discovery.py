import hashlib
import logging
import math
import uuid
from decimal import Decimal

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.db import IntegrityError, transaction

from weather.exceptions import WeatherAPIError
from weather.models import City, normalize_city_name
from weather.provider_budget import OpenWeatherRequestBudget
from weather.providers.openweather_geocoding import GeocodedCity, OpenWeatherGeocoder

logger = logging.getLogger(__name__)
CANDIDATE_SALT = "atmos-weather-city-candidate-v1"
GEOCODING_CACHE_SECONDS = 600
GEOCODING_LOCK_SECONDS = 15
CANONICAL_MATCH_DISTANCE_KM = 5


def _distance_km(lat1: Decimal, lon1: Decimal, lat2: Decimal, lon2: Decimal) -> float:
    radius_km = 6371.0
    phi1, phi2 = math.radians(float(lat1)), math.radians(float(lat2))
    delta_phi = math.radians(float(lat2 - lat1))
    delta_lambda = math.radians(float(lon2 - lon1))
    value = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return 2 * radius_km * math.asin(math.sqrt(min(1, value)))


def find_canonical_city(name: str, country_code: str, latitude: Decimal, longitude: Decimal):
    normalized_name = normalize_city_name(name)
    candidates = City.objects.filter(country_code=country_code, normalized_name=normalized_name)
    for city in candidates:
        if (
            _distance_km(city.latitude, city.longitude, latitude, longitude)
            <= CANONICAL_MATCH_DISTANCE_KM
        ):
            return city
    return None


class CityDiscoveryService:
    def __init__(self, geocoder=None):
        self.geocoder = geocoder

    def search(self, search: str, country_code: str = ""):
        normalized = normalize_city_name(search)
        local_query = City.objects.filter(normalized_name__icontains=normalized)
        if country_code:
            local_query = local_query.filter(country_code=country_code)
        status = "local_only"
        candidates = []

        if not settings.OPENWEATHER_API_KEY or settings.WEATHER_PROVIDER != "openweather":
            return local_query, candidates, status

        cache_key = self._cache_key(normalized, country_code)
        try:
            cached = cache.get(cache_key)
        except Exception:
            logger.warning("city_geocoding_cache_unavailable")
            return local_query, candidates, "unavailable"
        if cached is None:
            lock_key = f"{cache_key}:inflight"
            try:
                if not cache.add(lock_key, str(uuid.uuid4()), timeout=GEOCODING_LOCK_SECONDS):
                    cached = cache.get(cache_key)
                    if cached is None:
                        return local_query, candidates, "pending"
                else:
                    geocoder = self.geocoder or OpenWeatherGeocoder(
                        settings.OPENWEATHER_API_KEY,
                        request_budget=OpenWeatherRequestBudget(),
                    )
                    geocoded = geocoder.search(search, country_code)
                    cached = [self._serialize(item) for item in geocoded]
                    cache.set(cache_key, cached, timeout=GEOCODING_CACHE_SECONDS)
            except Exception as exc:
                logger.warning("city_geocoding_failed", extra={"error_type": type(exc).__name__})
                return local_query, candidates, "unavailable"
            status = "external"
        else:
            status = "cached"

        existing_ids = []
        for item in cached[:5] if isinstance(cached, list) else []:
            try:
                geocoded = self._deserialize(item)
                existing = find_canonical_city(
                    geocoded.name,
                    geocoded.country_code,
                    geocoded.latitude,
                    geocoded.longitude,
                )
                if existing:
                    existing_ids.append(existing.id)
                    continue
                token = signing.dumps(self._serialize(geocoded), salt=CANDIDATE_SALT, compress=True)
                candidates.append(
                    {
                        "candidate_token": token,
                        "name": geocoded.name,
                        "country_code": geocoded.country_code,
                        "latitude": str(geocoded.latitude),
                        "longitude": str(geocoded.longitude),
                        "state": geocoded.state,
                    }
                )
            except (TypeError, ValueError, signing.BadSignature, ArithmeticError):
                logger.warning("city_geocoding_cache_entry_invalid")

        if existing_ids:
            from django.db.models import Q

            local_query = City.objects.filter(
                Q(id__in=existing_ids) | Q(id__in=local_query.values("id"))
            )
        return local_query.order_by("name", "country_code", "id"), candidates, status

    @transaction.atomic
    def resolve(self, token: str) -> tuple[City, bool]:
        try:
            payload = signing.loads(token, salt=CANDIDATE_SALT, max_age=600)
            geocoded = self._deserialize(payload)
        except (signing.BadSignature, signing.SignatureExpired, KeyError, TypeError, ValueError):
            raise WeatherAPIError(
                "invalid_city_candidate", "The selected city result has expired or is invalid."
            ) from None

        city = find_canonical_city(
            geocoded.name,
            geocoded.country_code,
            geocoded.latitude,
            geocoded.longitude,
        )
        if city:
            return city, False
        try:
            with transaction.atomic():
                city = City.objects.create(
                    name=geocoded.name,
                    country_code=geocoded.country_code,
                    latitude=geocoded.latitude,
                    longitude=geocoded.longitude,
                    provider="openweather",
                )
                return city, True
        except IntegrityError:
            city = find_canonical_city(
                geocoded.name,
                geocoded.country_code,
                geocoded.latitude,
                geocoded.longitude,
            )
            if city:
                return city, False
            raise

    @staticmethod
    def _cache_key(normalized: str, country_code: str) -> str:
        digest = hashlib.sha256(f"{normalized}:{country_code}".encode()).hexdigest()
        return f"weather:geocoding:v1:{digest}"

    @staticmethod
    def _serialize(city: GeocodedCity) -> dict:
        return {
            "name": city.name,
            "country_code": city.country_code,
            "latitude": str(city.latitude),
            "longitude": str(city.longitude),
            "state": city.state,
        }

    @staticmethod
    def _deserialize(value: dict) -> GeocodedCity:
        name = value["name"]
        country = value["country_code"]
        latitude = Decimal(value["latitude"])
        longitude = Decimal(value["longitude"])
        state = value.get("state", "")
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 120
            or not isinstance(country, str)
            or len(country) != 2
            or not Decimal("-90") <= latitude <= Decimal("90")
            or not Decimal("-180") <= longitude <= Decimal("180")
            or not isinstance(state, str)
        ):
            raise ValueError("invalid cached city")
        return GeocodedCity(name, country, latitude, longitude, state[:80])
