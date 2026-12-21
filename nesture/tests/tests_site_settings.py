# -*- coding: utf-8 -*-
import datetime

from django.contrib.auth import get_user_model
from django.test import Client as HttpClient, TestCase

from nesture.models import Membership
from nesture.tests.utils import default_household, join


class HouseholdSettingsTestCase(TestCase):
    """The settings that used to be site-wide belong to a household now."""

    def setUp(self):
        self.household = default_household()
        self.owner = get_user_model().objects.create_user("owner", password="pw")
        join(self.owner)
        self.caregiver = get_user_model().objects.create_user("sitter", password="pw")
        join(self.caregiver, role=Membership.CAREGIVER)

    def client_for(self, user):
        client = HttpClient()
        client.force_login(user)
        return client

    def test_settings_default(self):
        page = self.client_for(self.owner).get("/settings/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(
            page.context["form"]["nap_start_max"].value(), datetime.time(18)
        )
        self.assertEqual(
            page.context["form"]["nap_start_min"].value(), datetime.time(6)
        )

    def test_settings_nap_start(self):
        params = {
            "name": "Home",
            "nap_start_max": "20:00:00",
            "nap_start_min": "09:00:00",
        }
        page = self.client_for(self.owner).post("/settings/", params, follow=True)
        self.assertEqual(page.status_code, 200)
        self.household.refresh_from_db()
        self.assertEqual(self.household.name, "Home")
        self.assertEqual(self.household.nap_start_max, datetime.time(20))
        self.assertEqual(self.household.nap_start_min, datetime.time(9))

    def test_nap_start_min_must_not_be_after_max(self):
        params = {
            "name": "Home",
            "nap_start_max": "09:00:00",
            "nap_start_min": "20:00:00",
        }
        page = self.client_for(self.owner).post("/settings/", params)
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["form"].errors)
        self.household.refresh_from_db()
        self.assertEqual(self.household.nap_start_min, datetime.time(6))

    def test_only_the_owner_can_open_them(self):
        client = self.client_for(self.caregiver)
        self.assertEqual(client.get("/settings/").status_code, 403)
        self.assertEqual(client.post("/settings/", {"name": "Mine"}).status_code, 403)
        self.household.refresh_from_db()
        self.assertNotEqual(self.household.name, "Mine")
