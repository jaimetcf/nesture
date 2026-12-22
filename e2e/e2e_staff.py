# -*- coding: utf-8 -*-
"""Platform staff: the user list, the admin, import and export."""

from django.contrib.auth import get_user_model

from core import models
from e2e.base import PASSWORD, E2ETestCase, expect

User = get_user_model()


class StaffUserPagesTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.staff = self.make_user(
            "staff@example.com", is_staff=True, is_superuser=True
        )
        self.log_in(self.staff)

    def test_the_user_list(self):
        self.make_user("mia@example.com")
        self.page.goto("/users/")
        expect(self.page.get_by_text("mia@example.com").first).to_be_visible()

    def test_create_edit_and_delete_a_user(self):
        self.page.goto("/users/add/")
        self.fill_form(
            {
                "username": "newuser",
                "first_name": "New",
                "email": "new@example.com",
                "password1": PASSWORD,
                "password2": PASSWORD,
            }
        )
        self.submit()
        user = User.objects.get(username="newuser")
        self.page.goto(f"/users/{user.pk}/edit/")
        self.fill_form({"first_name": "Renamed", "is_caregiver": True})
        self.submit()
        user.refresh_from_db()
        self.assertEqual(user.first_name, "Renamed")
        self.assertTrue(user.groups.filter(name__icontains="caregiver").exists())
        self.page.goto(f"/users/{user.pk}/delete/")
        self.page.click("button.btn-danger[type=submit]")
        self.assertFalse(User.objects.filter(pk=user.pk).exists())

    def test_unlock_a_locked_user(self):
        user = self.make_user("mia@example.com")
        self.page.goto(f"/users/{user.pk}/unlock/")
        expect(self.page.locator("body")).not_to_contain_text("Server Error")

    def test_the_admin_site_opens(self):
        self.assertEqual(self.page.goto("/admin/").status, 200)
        expect(self.page.get_by_text("Site administration")).to_be_visible()
        for url in (
            "/admin/nesture/household/",
            "/admin/core/child/",
            "/admin/auth/user/",
        ):
            self.assertEqual(self.page.goto(url).status, 200, url)

    def test_import_and_export_pages_open(self):
        for url in ("/admin/core/child/import/", "/admin/core/child/export/"):
            self.assertEqual(self.page.goto(url).status, 200, url)

    def test_export_children_as_csv(self):
        self.make_child(self.household_of(self.staff))
        self.page.goto("/admin/core/child/export/")
        self.page.select_option("select[name=format]", label="csv")
        with self.page.expect_download() as download:
            self.page.locator("select[name=format]").locator(
                "xpath=ancestor::form"
            ).locator("[type=submit]").last.click()
        self.assertIn("Bea", open(download.value.path(), encoding="utf-8").read())


class StaffAccessTests(E2ETestCase):
    def test_members_cannot_reach_the_user_pages_or_the_admin(self):
        owner = self.make_user("owner@example.com")
        self.log_in(owner)
        for url in ("/users/", "/users/add/", f"/users/{owner.pk}/edit/", "/admin/"):
            self.page.goto(url)
            self.assertNotIn("Site administration", self.page.content(), url)
            self.assertNotIn("Users", self.page.title(), url)

    def test_the_staff_menu_is_only_offered_to_staff(self):
        self.log_in(self.make_user("owner@example.com"))
        self.page.goto("/welcome/")
        self.open_user_menu()
        expect(self.page.locator("a:text-is('Database Admin')")).to_have_count(0)
        expect(self.page.locator("a:text-is('Users')")).to_have_count(0)
