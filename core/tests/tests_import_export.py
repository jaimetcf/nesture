# -*- coding: utf-8 -*-
import datetime
import importlib
import os
import tablib

from django.core.management import call_command
from django.core.management.color import no_style
from django.db import connection
from django.test import TestCase

from core import admin, models
from nesture.tests.utils import default_household, join


class ImportTestCase(TestCase):
    base_path = os.path.dirname(__file__) + "/import/"
    admin_module = importlib.import_module("core.admin")
    model_module = importlib.import_module("core.models")

    def setUp(self):
        call_command("migrate", verbosity=0)
        # The data to be imported uses 2020-02-10 as a basis and Child ID 1.
        # Postgres sequences are not rolled back between tests, so restart this one.
        with connection.cursor() as cursor:
            for sql in connection.ops.sequence_reset_by_name_sql(
                no_style(), [{"table": models.Child._meta.db_table, "column": "id"}]
            ):
                cursor.execute(sql)
        birth_date = datetime.date(year=2020, month=2, day=10)
        models.Child.objects.create(
            household=default_household(),
            first_name="Child",
            last_name="One",
            birth_date=birth_date,
        ).save()

    def get_dataset(self, model_name):
        with open(self.base_path + model_name + ".csv", "r") as f:
            data = f.read()
        dataset = tablib.Dataset().load(data)
        # Children and tags belong to a household, which an import has to name.
        if model_name in ("child", "tag"):
            dataset.append_col(
                [default_household().pk] * len(dataset), header="household"
            )
        return dataset

    def import_data(self, model, count):
        dataset = self.get_dataset(model._meta.model_name)
        resource_class = getattr(
            self.admin_module, model.__name__ + "ImportExportResource"
        )
        resource = resource_class()
        result = resource.import_data(dataset, dry_run=False)
        self.assertFalse(result.has_validation_errors())
        self.assertFalse(result.has_errors())
        self.assertEqual(model.objects.count(), count)

    def test_bmi(self):
        self.import_data(models.BMI, 5)

    def test_child(self):
        self.import_data(models.Child, 2)

    def test_child_invalid(self):
        dataset = self.get_dataset("diaperchange-invalid-child")
        resource = admin.DiaperChangeImportExportResource()
        result = resource.import_data(dataset, dry_run=False)
        self.assertTrue(result.has_validation_errors())

    def test_diaperchange(self):
        self.import_data(models.DiaperChange, 75)

    def test_feeding(self):
        self.import_data(models.Feeding, 40)

    def test_headercircumference(self):
        self.import_data(models.HeadCircumference, 5)

    def test_height(self):
        self.import_data(models.Height, 5)

    def test_note(self):
        self.import_data(models.Note, 1)

    def test_pumping(self):
        self.import_data(models.Pumping, 23)

    def test_sleep(self):
        self.import_data(models.Sleep, 39)

    def test_tag(self):
        self.import_data(models.Tag, 10)

    def test_tagged(self):
        self.import_data(models.Tag, 10)
        self.import_data(models.Temperature, 23)
        tests = [
            (65, ["ten", "method"]),
            (70, ["our", "you", "everybody", "ten", "military"]),
            (71, ["you", "treatment", "method"]),
            (75, ["everybody"]),
            (78, ["our", "treatment", "surface"]),
        ]
        for pk, tags in tests:
            entry = models.Temperature.objects.get(pk=pk)
            self.assertQuerySetEqual(entry.tags.names(), tags, ordered=False)

    def test_temperature(self):
        self.import_data(models.Temperature, 23)

    def test_tummytime(self):
        self.import_data(models.TummyTime, 36)

    def test_weight(self):
        self.import_data(models.Weight, 5)
