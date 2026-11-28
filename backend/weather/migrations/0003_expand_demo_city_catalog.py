from decimal import Decimal
from unicodedata import combining, normalize

from django.db import migrations

CITIES = (
    ("Bogotá", "CO", "4.711000", "-74.072100", "demo-bogota-co"),
    ("Cúcuta", "CO", "7.889100", "-72.496700", "demo-cucuta-co"),
    ("Medellín", "CO", "6.244200", "-75.581200", "demo-medellin-co"),
    ("Cali", "CO", "3.451600", "-76.532000", "demo-cali-co"),
    ("Bucaramanga", "CO", "7.119300", "-73.122700", "demo-bucaramanga-co"),
    ("New York", "US", "40.712800", "-74.006000", "demo-new-york-us"),
    ("Miami", "US", "25.761700", "-80.191800", "demo-miami-us"),
    ("London", "GB", "51.507400", "-0.127800", "demo-london-gb"),
    ("Madrid", "ES", "40.416800", "-3.703800", "demo-madrid-es"),
    ("Paris", "FR", "48.856600", "2.352200", "demo-paris-fr"),
    ("Tokyo", "JP", "35.676200", "139.650300", "demo-tokyo-jp"),
    ("Buenos Aires", "AR", "-34.603700", "-58.381600", "demo-buenos-aires-ar"),
)


def normalized(value):
    return "".join(
        char
        for char in normalize("NFKD", " ".join(value.casefold().split()))
        if not combining(char)
    )


def seed_cities(apps, schema_editor):
    city_model = apps.get_model("weather", "City")
    for name, country, latitude, longitude, provider_id in CITIES:
        city, created = city_model.objects.get_or_create(
            country_code=country,
            latitude=Decimal(latitude),
            longitude=Decimal(longitude),
            defaults={
                "name": name,
                "normalized_name": normalized(name),
                "provider": "demo",
                "provider_city_id": provider_id,
            },
        )
        # Keep the original Bogota UUID and observations while correcting its display name.
        if not created and country == "CO" and name == "Bogotá" and city.name == "Bogota":
            city.name = name
            city.normalized_name = "bogota"
            city.save(update_fields=["name", "normalized_name"])


class Migration(migrations.Migration):
    dependencies = [("weather", "0002_demo_cities")]
    operations = [migrations.RunPython(seed_cities, migrations.RunPython.noop)]
