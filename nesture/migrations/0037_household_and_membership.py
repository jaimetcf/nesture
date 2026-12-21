import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("nesture", "0036_settings_access_expires"),
    ]

    operations = [
        migrations.CreateModel(
            name="Household",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=255, verbose_name="Name")),
                (
                    "created",
                    models.DateTimeField(auto_now_add=True, verbose_name="Created"),
                ),
                (
                    "nap_start_min",
                    models.TimeField(
                        default=datetime.time(6),
                        help_text="The minimum default time that a sleep entry is consider a nap. If set the nap property will be preselected if the start time is within the bounds.",
                        verbose_name="Default minimum nap start time",
                    ),
                ),
                (
                    "nap_start_max",
                    models.TimeField(
                        default=datetime.time(18),
                        help_text="The maximum default time that a sleep entry is consider a nap. If set the nap property will be preselected if the start time is within the bounds.",
                        verbose_name="Default maximum nap start time",
                    ),
                ),
                (
                    "feeding_diff_end",
                    models.BooleanField(
                        default=False,
                        help_text="Use feeding end instead of start time for displaying time between feedings",
                        verbose_name="Time diff between feedings based on end",
                    ),
                ),
            ],
            options={
                "verbose_name": "Household",
                "verbose_name_plural": "Households",
                "ordering": ["name", "id"],
            },
        ),
        migrations.CreateModel(
            name="Membership",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("owner", "Owner"),
                            ("caregiver", "Caregiver"),
                            ("read_only", "Read-only"),
                        ],
                        default="caregiver",
                        max_length=20,
                        verbose_name="Role",
                    ),
                ),
                (
                    "created",
                    models.DateTimeField(auto_now_add=True, verbose_name="Created"),
                ),
                (
                    "household",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to="nesture.household",
                        verbose_name="Household",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="User",
                    ),
                ),
            ],
            options={
                "verbose_name": "Membership",
                "verbose_name_plural": "Memberships",
                "ordering": ["household", "user"],
            },
        ),
        migrations.AddConstraint(
            model_name="membership",
            constraint=models.UniqueConstraint(
                fields=("user", "household"), name="unique_membership"
            ),
        ),
    ]
