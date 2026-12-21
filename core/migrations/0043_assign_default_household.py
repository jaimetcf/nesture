from django.db import migrations

DEFAULT_NAME = "Default household"


def assign_default_household(apps, schema_editor):
    """
    Put everything that already exists into one household.

    Before households there was a single shared pool of data, so the faithful
    translation is one household holding all of it, with every existing user a
    member: staff and superusers as owners, the read-only group as read-only,
    everyone else as caregivers. A database with no data gets no household.
    """
    Household = apps.get_model("nesture", "Household")
    Membership = apps.get_model("nesture", "Membership")
    User = apps.get_model("auth", "User")
    Child = apps.get_model("core", "Child")
    Tag = apps.get_model("core", "Tag")
    Timer = apps.get_model("core", "Timer")

    if not (
        Child.objects.exists()
        or Tag.objects.exists()
        or Timer.objects.exists()
        or User.objects.exists()
    ):
        return

    household, _ = Household.objects.get_or_create(name=DEFAULT_NAME)
    Child.objects.filter(household__isnull=True).update(household=household)
    Tag.objects.filter(household__isnull=True).update(household=household)
    Timer.objects.filter(household__isnull=True).update(household=household)

    for user in User.objects.all():
        if user.is_superuser or user.is_staff:
            role = "owner"
        elif user.groups.filter(name="read_only").exists():
            role = "read_only"
        else:
            role = "caregiver"
        Membership.objects.get_or_create(
            user=user, household=household, defaults={"role": role}
        )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0042_household"),
    ]

    operations = [
        migrations.RunPython(assign_default_household, migrations.RunPython.noop),
    ]
