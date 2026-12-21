from django.db import migrations, models


def set_napping(apps, schema_editor):
    # Never run (superseded by 0028, see below); uses the historical model.
    Sleep = apps.get_model("core", "Sleep")
    for sleep in Sleep.objects.all():
        sleep.save()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0014_alter_child_slug"),
    ]

    operations = [
        migrations.AddField(
            model_name="sleep",
            name="napping",
            field=models.BooleanField(null=True, verbose_name="Napping"),
        ),
        # Migration superseded by 0028_alter_sleep_options_remove_sleep_napping_sleep_nap.py
        # migrations.RunPython(set_napping, reverse_code=migrations.RunPython.noop),
        migrations.AlterField(
            model_name="sleep",
            name="napping",
            field=models.BooleanField(verbose_name="Napping"),
        ),
    ]
