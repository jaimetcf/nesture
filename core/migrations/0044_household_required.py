import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0043_assign_default_household"),
    ]

    operations = [
        migrations.AlterField(
            model_name="child",
            name="household",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="children",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
        migrations.AlterField(
            model_name="tag",
            name="household",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tags",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
        migrations.AlterField(
            model_name="timer",
            name="household",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="timers",
                to="nesture.household",
                verbose_name="Household",
            ),
        ),
        # Slugs and tag names were unique across the whole table. They are
        # unique within a household now.
        migrations.AlterField(
            model_name="child",
            name="slug",
            field=models.SlugField(
                allow_unicode=True, editable=False, max_length=100, verbose_name="Slug"
            ),
        ),
        migrations.AddConstraint(
            model_name="child",
            constraint=models.UniqueConstraint(
                fields=("household", "slug"), name="unique_child_slug_per_household"
            ),
        ),
        migrations.AlterField(
            model_name="tag",
            name="name",
            field=models.CharField(max_length=100, verbose_name="name"),
        ),
        migrations.AlterField(
            model_name="tag",
            name="slug",
            field=models.SlugField(
                allow_unicode=True, max_length=100, verbose_name="slug"
            ),
        ),
        migrations.AddConstraint(
            model_name="tag",
            constraint=models.UniqueConstraint(
                fields=("household", "name"), name="unique_tag_name_per_household"
            ),
        ),
        migrations.AddConstraint(
            model_name="tag",
            constraint=models.UniqueConstraint(
                fields=("household", "slug"), name="unique_tag_slug_per_household"
            ),
        ),
    ]
