from django.conf import settings

from weather.exceptions import ProviderError
from weather.provider_budget import OpenWeatherRequestBudget
from weather.providers.demo import DemoWeatherProvider
from weather.providers.openweather import OpenWeatherProvider


def build_weather_provider():
    if settings.WEATHER_PROVIDER == "demo":
        return DemoWeatherProvider()
    if settings.WEATHER_PROVIDER == "openweather":
        return OpenWeatherProvider(
            settings.OPENWEATHER_API_KEY,
            settings.OPENWEATHER_BASE_URL,
            settings.WEATHER_REQUEST_TIMEOUT_SECONDS,
            settings.WEATHER_MAX_RETRIES,
            request_budget=OpenWeatherRequestBudget(),
        )
    raise ProviderError("unknown_provider")
