import hashlib
import json
from datetime import datetime
from pathlib import Path

from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from weather.models import City, WeatherData

MAX_BYTES = 32 * 1024 * 1024
PROVIDERS = ("openweather", "demo")


def snapshot_rows():
    cities = City.objects.exclude(normalized_name__startswith="atmos eval ").order_by("pk")
    weather = WeatherData.objects.filter(city__in=cities, provider__in=PROVIDERS).order_by("pk")
    return serializers.serialize("python", cities) + serializers.serialize("python", weather)


class SnapshotEncoder(DjangoJSONEncoder):
    def default(self, value):
        if isinstance(value, datetime):
            return value.isoformat()
        return super().default(value)


def canonical(rows):
    return json.dumps(rows, cls=SnapshotEncoder, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


class Command(BaseCommand):
    help = "Export assessment cities and weather only, or import into a fresh deployment database."

    def add_arguments(self, parser):
        parser.add_argument("operation", choices=("export", "import"))
        parser.add_argument("path", type=Path)

    def handle(self, *args, **options):
        path = options["path"]
        try:
            if options["operation"] == "export":
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    rows = snapshot_rows()
                raw = canonical(rows)
                if len(raw) > MAX_BYTES:
                    raise CommandError("Snapshot exceeds the assessment size limit.")
                with path.open("xb") as output:
                    output.write(raw)
            else:
                with path.open("rb") as source:
                    raw = source.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise CommandError("Snapshot exceeds the assessment size limit.")
                rows = json.loads(raw)
                self.import_rows(rows)
        except (OSError, ValueError) as exc:
            raise CommandError("Could not read or write the weather snapshot.") from exc
        city_count = sum(row["model"] == "weather.city" for row in rows)
        self.stdout.write(
            f"cities={city_count} observations={len(rows) - city_count} "
            f"sha256={hashlib.sha256(canonical(rows)).hexdigest()}"
        )

    @staticmethod
    @transaction.atomic
    def import_rows(rows):
        if not isinstance(rows, list) or not rows:
            raise CommandError("A nonempty weather snapshot is required.")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("fields"), dict):
                raise CommandError("Invalid weather snapshot row.")
            model, fields = row.get("model"), row["fields"]
            if model == "weather.city":
                if fields.get("normalized_name", "").casefold().startswith("atmos eval "):
                    raise CommandError("Evaluation cities are excluded.")
            elif model != "weather.weatherdata" or fields.get("provider") not in PROVIDERS:
                raise CommandError("Only assessment weather models and providers are accepted.")
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE weather_city, weather_weatherdata IN ACCESS EXCLUSIVE MODE")
        if (
            WeatherData.objects.exists()
            or City.objects.exclude(provider="demo", provider_city_id__startswith="demo-").exists()
        ):
            raise CommandError("The destination is not an empty assessment database.")
        seed_ids = set(City.objects.values_list("provider_city_id", flat=True))
        imported_seed_ids = {
            row["fields"].get("provider_city_id") for row in rows if row["model"] == "weather.city"
        }
        if not seed_ids <= imported_seed_ids:
            raise CommandError("The snapshot must contain the seeded city catalog.")
        # Fresh migrations generate different UUIDs. Replace only verified seed-only rows.
        City.objects.all().delete()
        for item in serializers.deserialize("python", rows):
            item.save()
        if canonical(snapshot_rows()) != canonical(rows):
            raise CommandError("Restored counts or checksum differ; import rolled back.")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT setval(pg_get_serial_sequence('weather_weatherdata','id'), "
                "COALESCE(MAX(id), 1), COALESCE(MAX(id), 0) > 0) FROM weather_weatherdata"
            )
