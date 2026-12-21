from django.db import migrations


def assign_default_household(apps, schema_editor):
    """Existing endpoints go to the household that took over existing data."""
    Household = apps.get_model("nesture", "Household")
    Endpoint = apps.get_model("webhooks", "WebhookEndpoint")
    if not Endpoint.objects.exists():
        return
    household, _ = Household.objects.get_or_create(name="Default household")
    Endpoint.objects.filter(household__isnull=True).update(household=household)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0043_assign_default_household"),
        ("webhooks", "0002_household"),
    ]

    operations = [
        migrations.RunPython(assign_default_household, migrations.RunPython.noop),
    ]
