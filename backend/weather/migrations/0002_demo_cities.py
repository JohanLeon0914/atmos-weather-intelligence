from decimal import Decimal

from django.db import migrations

DEMO_CITIES = (
    ("Bogota", "CO", Decimal("4.711000"), Decimal("-74.072100"), "demo-bogota-co"),
    ("London", "GB", Decimal("51.507400"), Decimal("-0.127800"), "demo-london-gb"),
)


def create_demo_cities(apps, schema_editor):
    city_model = apps.get_model("weather", "City")
    for name, country, latitude, longitude, provider_id in DEMO_CITIES:
        city_model.objects.get_or_create(
            country_code=country,
            latitude=latitude,
            longitude=longitude,
            defaults={
                "name": name,
                "normalized_name": name.casefold(),
                "provider": "demo",
                "provider_city_id": provider_id,
            },
        )


def remove_demo_cities(apps, schema_editor):
    apps.get_model("weather", "City").objects.filter(
        provider="demo", provider_city_id__in=[city[4] for city in DEMO_CITIES]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("weather", "0001_initial")]
    operations = [migrations.RunPython(create_demo_cities, remove_demo_cities)]
