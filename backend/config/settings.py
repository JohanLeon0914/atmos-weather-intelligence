import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name, str(default)).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ImproperlyConfigured(f"{name} must be a boolean value")


def env_int(name: str, default: int, minimum: int = 0) -> int:
    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer") from exc
    if value < minimum:
        raise ImproperlyConfigured(f"{name} must be at least {minimum}")
    return value


def env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


ENVIRONMENT = os.getenv("ATMOS_ENV", "development").strip().lower()
DEBUG = env_bool("DJANGO_DEBUG", ENVIRONMENT == "development")
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if ENVIRONMENT == "production":
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is required in production")
    SECRET_KEY = "atmos-local-development-only-change-me"

if ENVIRONMENT == "production":
    required_production_settings = (
        "DJANGO_ALLOWED_HOSTS",
        "DJANGO_CSRF_TRUSTED_ORIGINS",
        "WEBSOCKET_ALLOWED_ORIGINS",
        "POSTGRES_PASSWORD",
    )
    missing_settings = [name for name in required_production_settings if not os.getenv(name)]
    if missing_settings:
        raise ImproperlyConfigured(
            f"Required production settings are missing: {', '.join(missing_settings)}"
        )

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend,testserver")
CSRF_TRUSTED_ORIGINS = env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
)
WEBSOCKET_ALLOWED_ORIGINS = env_list(
    "WEBSOCKET_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "channels",
    "health",
    "weather",
    "agents",
]

MIDDLEWARE = [
    "config.middleware.ControlledDatabaseFailureMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

TEST_DATABASE_TIMEOUT_MS = 60_000 if ENVIRONMENT == "test" else 3_500
TEST_DATABASE_LOCK_TIMEOUT_MS = 60_000 if ENVIRONMENT == "test" else 1_500
POSTGRES_STATEMENT_TIMEOUT_MS = env_int(
    "POSTGRES_STATEMENT_TIMEOUT_MS", TEST_DATABASE_TIMEOUT_MS, 100
)
POSTGRES_LOCK_TIMEOUT_MS = env_int("POSTGRES_LOCK_TIMEOUT_MS", TEST_DATABASE_LOCK_TIMEOUT_MS, 100)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "atmos"),
        "USER": os.getenv("POSTGRES_USER", "atmos"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "atmos-local-only"),
        "HOST": os.getenv("POSTGRES_HOST", "postgres"),
        "PORT": env_int("POSTGRES_PORT", 5432, 1),
        # Persistent connections are useful for the app server but can outlive
        # temporary pytest databases, especially across Channels' sync workers.
        "CONN_MAX_AGE": env_int("POSTGRES_CONN_MAX_AGE", 0 if ENVIRONMENT == "test" else 60),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {
            "connect_timeout": env_int("DEPENDENCY_CHECK_TIMEOUT_SECONDS", 2, 1),
            "options": (
                f"-c statement_timeout={POSTGRES_STATEMENT_TIMEOUT_MS} "
                f"-c lock_timeout={POSTGRES_LOCK_TIMEOUT_MS}"
            ),
        },
    }
}

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "TIMEOUT": env_int("WEATHER_CACHE_TTL_SECONDS", 300, 1),
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "SOCKET_CONNECT_TIMEOUT": env_int("DEPENDENCY_CHECK_TIMEOUT_SECONDS", 2, 1),
            "SOCKET_TIMEOUT": env_int("DEPENDENCY_CHECK_TIMEOUT_SECONDS", 2, 1),
        },
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
            "capacity": 1500,
            "expiry": 10,
        },
    }
}

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 60
CELERY_TIMEZONE = "UTC"
CELERY_BEAT_SCHEDULE = {
    "dispatch-monitored-weather-refresh": {
        "task": "weather.dispatch_monitored_refreshes",
        "schedule": env_int("WEATHER_REFRESH_INTERVAL_SECONDS", 300, 60),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "config.exceptions.safe_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "weather_read": "120/min",
        "weather_city_search": "10/min",
        "weather_refresh": "20/min",
        "weather_export": "10/min",
    },
}

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
if ENVIRONMENT == "production":
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = env_int("DJANGO_SECURE_HSTS_SECONDS", 3600)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    if env_bool("ATMOS_CLOUD_RUN"):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
        SECURE_REDIRECT_EXEMPT = [r"^health/live/$"]

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "config.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django.server": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "django.db.backends": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        # httpx emits full request URLs at INFO, including OpenWeather's query-string API key.
        "httpx": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "httpcore": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}

WEATHER_PROVIDER = os.getenv("WEATHER_PROVIDER", "demo").strip().lower()
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "").strip()
OPENWEATHER_BASE_URL = "https://api.openweathermap.org/data/2.5/weather"
OPENWEATHER_MIN_REFRESH_INTERVAL_SECONDS = env_int(
    "OPENWEATHER_MIN_REFRESH_INTERVAL_SECONDS", 600, 600
)
OPENWEATHER_PERMANENT_CITY_IDS = env_list("OPENWEATHER_PERMANENT_CITY_IDS", "")
OPENWEATHER_REQUEST_BUDGET_PER_MINUTE = env_int("OPENWEATHER_REQUEST_BUDGET_PER_MINUTE", 30, 1)
OPENWEATHER_REQUEST_BUDGET_PER_MONTH = env_int("OPENWEATHER_REQUEST_BUDGET_PER_MONTH", 10000, 1)
WEATHER_CACHE_TTL_SECONDS = env_int("WEATHER_CACHE_TTL_SECONDS", 300, 1)
MONITORED_CITY_LEASE_SECONDS = env_int("MONITORED_CITY_LEASE_SECONDS", 1800, 60)
WEATHER_REFRESH_INTERVAL_SECONDS = env_int("WEATHER_REFRESH_INTERVAL_SECONDS", 300, 60)
WEATHER_REQUEST_TIMEOUT_SECONDS = env_int("WEATHER_REQUEST_TIMEOUT_SECONDS", 5, 1)
WEATHER_MAX_RETRIES = env_int("WEATHER_MAX_RETRIES", 2)
WEATHER_REFRESH_LOCK_SECONDS = env_int("WEATHER_REFRESH_LOCK_SECONDS", 30, 10)
WEATHER_REFRESH_LOCK_WAIT_MILLISECONDS = env_int("WEATHER_REFRESH_LOCK_WAIT_MILLISECONDS", 500, 0)
MAX_MONITORED_CITIES = env_int("MAX_MONITORED_CITIES", 100, 1)
MAX_REFRESH_DISPATCH_BATCH = env_int("MAX_REFRESH_DISPATCH_BATCH", 50, 1)
MAX_WEBSOCKET_SUBSCRIPTIONS = env_int("MAX_WEBSOCKET_SUBSCRIPTIONS", 2, 1)
MAX_WEBSOCKET_MESSAGE_BYTES = env_int("MAX_WEBSOCKET_MESSAGE_BYTES", 4096, 256)
MAX_WEBSOCKET_MESSAGES_PER_MINUTE = env_int("MAX_WEBSOCKET_MESSAGES_PER_MINUTE", 60, 1)
MAX_HISTORY_RANGE_DAYS = env_int("MAX_HISTORY_RANGE_DAYS", 31, 1)
MAX_CSV_EXPORT_RANGE_DAYS = env_int("MAX_CSV_EXPORT_RANGE_DAYS", 90, 1)
MAX_CSV_EXPORT_ROWS = env_int("MAX_CSV_EXPORT_ROWS", 50000, 1)
AGENT_MAX_TOOL_ITERATIONS = env_int("AGENT_MAX_TOOL_ITERATIONS", 5, 1)
LLM_MODEL = os.getenv("LLM_MODEL", "gemini/gemini-2.5-flash").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GOOGLE_APPLICATION_CREDENTIALS = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
GOOGLE_CLOUD_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
GOOGLE_CLOUD_LOCATION = os.getenv("GOOGLE_CLOUD_LOCATION", "").strip()
AGENT_TIMEOUT_SECONDS = env_int("AGENT_TIMEOUT_SECONDS", 30, 1)
AGENT_LLM_REQUEST_TIMEOUT_SECONDS = env_int("AGENT_LLM_REQUEST_TIMEOUT_SECONDS", 20, 1)
AGENT_MAX_RETRIES = env_int("AGENT_MAX_RETRIES", 1, 0)
AGENT_MAX_OUTPUT_TOKENS = env_int("AGENT_MAX_OUTPUT_TOKENS", 600, 1)
AGENT_MAX_OUTPUT_CHARS = env_int("AGENT_MAX_OUTPUT_CHARS", 4000, 100)
AGENT_MAX_CONTEXT_MESSAGES = env_int("AGENT_MAX_CONTEXT_MESSAGES", 12, 2)
AGENT_MAX_TOOL_CALLS = env_int("AGENT_MAX_TOOL_CALLS", 8, 1)
AGENT_MAX_INPUT_CHARS = env_int("AGENT_MAX_INPUT_CHARS", 4000, 1)
AGENT_MAX_REQUEST_BYTES = env_int("AGENT_MAX_REQUEST_BYTES", 8192, 256)
AGENT_MAX_PAGE_SIZE = env_int("AGENT_MAX_PAGE_SIZE", 50, 1)
AGENT_REQUESTS_PER_MINUTE = env_int("AGENT_REQUESTS_PER_MINUTE", 8, 1)
WEATHER_SCHEDULED_REFRESH_ENABLED = env_bool("WEATHER_SCHEDULED_REFRESH_ENABLED", True)
