import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nesture", "0037_household_and_membership"),
        ("core", "0041_previous_entry_indexes"),
    ]

    operations = [
        migrations.AddField(
            model_name="child",
            name="household",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="children",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
        migrations.AddField(
            model_name="tag",
            name="household",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tags",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
        migrations.AddField(
            model_name="timer",
            name="household",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="timers",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
    ]
