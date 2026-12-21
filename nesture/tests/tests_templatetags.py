# -*- coding: utf-8 -*-
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.utils import timezone

from core.models import Child
from nesture.templatetags import nesture
from nesture.tests.utils import default_household, join


class TemplateTagsTestCase(TestCase):
    @staticmethod
    def context():
        return {"request": SimpleNamespace(household=default_household())}

    def test_child_count(self):
        self.assertEqual(nesture.get_child_count(self.context()), 0)
        Child.objects.create(
            household=default_household(),
            first_name="Test",
            last_name="Child",
            birth_date=timezone.localdate(),
        )
        self.assertEqual(nesture.get_child_count(self.context()), 1)
        Child.objects.create(
            household=default_household(),
            first_name="Test",
            last_name="Child 2",
            birth_date=timezone.localdate(),
        )
        self.assertEqual(nesture.get_child_count(self.context()), 2)

    def test_user_is_read_only(self):
        user = get_user_model().objects.create_user(
            username="readonly", password="readonly", is_superuser=False, is_staff=False
        )
        join(user)
        self.assertFalse(nesture.user_is_read_only(user))

        group = Group.objects.get(name=settings.NESTURE["READ_ONLY_GROUP_NAME"])
        user.groups.add(group)
        self.assertTrue(nesture.user_is_read_only(user))

    def test_user_is_caregiver(self):
        user = get_user_model().objects.create_user(
            username="caregiver",
            password="caregiver",
            is_superuser=False,
            is_staff=False,
        )
        join(user)
        self.assertFalse(nesture.user_is_caregiver(user))

        group = Group.objects.get(name=settings.NESTURE["CAREGIVER_GROUP_NAME"])
        user.groups.add(group)
        self.assertTrue(nesture.user_is_caregiver(user))
        self.assertFalse(nesture.user_is_read_only(user))
