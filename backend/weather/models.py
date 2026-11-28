import uuid
from decimal import Decimal
from unicodedata import combining, normalize

from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q


def normalize_city_name(value: str) -> str:
    decomposed = normalize("NFKD", " ".join(value.casefold().split()))
    return "".join(char for char in decomposed if not combining(char))


class City(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    normalized_name = models.CharField(max_length=120, db_index=True)
    country_code = models.CharField(max_length=2, validators=[RegexValidator(r"^[A-Z]{2}$")])
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("-90")), MaxValueValidator(Decimal("90"))],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("-180")), MaxValueValidator(Decimal("180"))],
    )
    provider = models.CharField(max_length=40, blank=True)
    provider_city_id = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "country_code", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["country_code", "latitude", "longitude"],
                name="weather_city_canonical_unique",
            ),
            models.UniqueConstraint(
                fields=["provider", "provider_city_id"],
                condition=~Q(provider_city_id=""),
                name="weather_city_provider_id_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name}, {self.country_code}"

    def save(self, *args, **kwargs):
        self.name = self.name.strip()
        self.normalized_name = normalize_city_name(self.name)
        self.country_code = self.country_code.strip().upper()
        self.latitude = Decimal(self.latitude).quantize(Decimal("0.000001"))
        self.longitude = Decimal(self.longitude).quantize(Decimal("0.000001"))
        self.full_clean()
        return super().save(*args, **kwargs)


class WeatherData(models.Model):
    city = models.ForeignKey(City, on_delete=models.PROTECT, related_name="observations")
    temperature_c = models.DecimalField(max_digits=6, decimal_places=2)
    humidity_percent = models.PositiveSmallIntegerField()
    wind_speed_mps = models.DecimalField(max_digits=6, decimal_places=2)
    timestamp = models.DateTimeField()
    ingested_at = models.DateTimeField(auto_now_add=True)
    provider = models.CharField(max_length=40)
    provider_observation_id = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["-timestamp", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(temperature_c__gte=-100, temperature_c__lte=70),
                name="weather_temperature_range",
            ),
            models.CheckConstraint(
                condition=Q(humidity_percent__gte=0, humidity_percent__lte=100),
                name="weather_humidity_range",
            ),
            models.CheckConstraint(
                condition=Q(wind_speed_mps__gte=0, wind_speed_mps__lte=150),
                name="weather_wind_range",
            ),
            models.UniqueConstraint(
                fields=["city", "provider", "timestamp"], name="weather_observation_identity_unique"
            ),
            models.UniqueConstraint(
                fields=["provider", "provider_observation_id"],
                condition=~Q(provider_observation_id=""),
                name="weather_provider_observation_unique",
            ),
        ]
        indexes = [
            models.Index(fields=["city", "-timestamp", "-id"], name="weather_city_time_id_idx"),
            models.Index(fields=["-timestamp"], name="weather_timestamp_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.city} at {self.timestamp.isoformat()}"
