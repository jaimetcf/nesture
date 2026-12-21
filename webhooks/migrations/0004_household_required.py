import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("webhooks", "0003_assign_default_household"),
    ]

    operations = [
        migrations.AlterField(
            model_name="webhookendpoint",
            name="household",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="webhook_endpoints",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
    ]
