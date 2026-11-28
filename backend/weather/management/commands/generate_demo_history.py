from datetime import UTC, datetime, timedelta

from django.core.management.base import BaseCommand, CommandError

from weather.models import City, WeatherData
from weather.providers.demo import DemoWeatherProvider


class Command(BaseCommand):
    help = "Generate bounded, deterministic synthetic observations for demo cities."

    max_days = 7
    max_cities = 20
    min_interval_minutes = 5

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7)
        parser.add_argument("--interval-minutes", type=int, default=60)
        parser.add_argument("--city-id", action="append", default=[])

    def handle(self, *args, **options):
        days = options["days"]
        interval = options["interval_minutes"]
        if not 1 <= days <= self.max_days:
            raise CommandError("--days must be between 1 and 7.")
        if not self.min_interval_minutes <= interval <= 1440:
            raise CommandError("--interval-minutes must be between 5 and 1440.")

        query = City.objects.filter(provider="demo").order_by("id")
        city_ids = options["city_id"]
        if city_ids:
            query = query.filter(id__in=city_ids)
        cities = list(query[: self.max_cities + 1])
        if city_ids and len(cities) != len(set(city_ids)):
            raise CommandError("Every --city-id must identify an existing demo city.")
        if len(cities) > self.max_cities:
            raise CommandError(
                "The command supports at most 20 demo cities; specify --city-id to select "
                "a bounded subset."
            )
        if not cities:
            self.stdout.write("No demo cities found; no observations generated.")
            return

        step = interval * 60
        end_epoch = int(datetime.now(UTC).timestamp() // step) * step
        end = datetime.fromtimestamp(end_epoch, UTC)
        start = end - timedelta(days=days)
        timestamps = [
            datetime.fromtimestamp(epoch, UTC)
            for epoch in range(int(start.timestamp()), end_epoch + 1, step)
        ]
        provider = DemoWeatherProvider()
        total_created = 0

        for city in cities:
            existing = set(
                WeatherData.objects.filter(
                    city=city,
                    provider="demo",
                    timestamp__gte=start,
                    timestamp__lte=end,
                ).values_list("timestamp", flat=True)
            )
            before = len(existing)
            rows = []
            for timestamp in timestamps:
                if timestamp in existing:
                    continue
                observation = provider.observation_at(city, timestamp)
                rows.append(
                    WeatherData(
                        city=city,
                        temperature_c=observation.temperature_c,
                        humidity_percent=observation.humidity_percent,
                        wind_speed_mps=observation.wind_speed_mps,
                        timestamp=observation.timestamp,
                        provider=observation.provider,
                        provider_observation_id=observation.provider_observation_id,
                    )
                )
            WeatherData.objects.bulk_create(rows, ignore_conflicts=True, batch_size=1000)
            after = WeatherData.objects.filter(
                city=city,
                provider="demo",
                timestamp__gte=start,
                timestamp__lte=end,
            ).count()
            created = max(0, after - before)
            total_created += created
            self.stdout.write(f"{city.name}, {city.country_code}: created {created} observations")

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {total_created} synthetic observations across {len(cities)} cities "
                f"({days} days, {interval}-minute interval). Existing rows were preserved."
            )
        )
