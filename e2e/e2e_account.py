# -*- coding: utf-8 -*-
"""The signed-in user's own account: settings, email, deletion, API tokens."""

import unittest

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token

from e2e.base import PASSWORD, E2ETestCase, expect
from nesture.models import ApiToken, Household, Membership

User = get_user_model()


class UserMenuTests(E2ETestCase):
    def test_the_user_menu_leads_to_the_account_pages(self):
        self.log_in(self.make_user())
        for text, url in (
            ("Settings", "/user/settings/"),
            ("Password", "/user/password/"),
            ("Email", "/user/email/"),
            ("Two-factor login", "/user/two-factor/"),
            ("API tokens", "/user/tokens/"),
            ("Add a device", "/user/add-device/"),
            ("Delete account", "/user/delete/"),
        ):
            self.page.goto("/welcome/")
            self.open_user_menu()
            self.page.locator(
                f"#nav-user-menu-link ~ .dropdown-menu a:text-is('{text}')"
            ).click()
            expect(self.page).to_have_url(self.url(url))


class UserSettingsTests(E2ETestCase):
    def test_change_name_and_dashboard_settings(self):
        user = self.make_user("mia@example.com")
        self.log_in(user)
        self.page.goto("/user/settings/")
        self.fill_form(
            {"first_name": "Mia", "last_name": "Smith", "dashboard_hide_empty": True}
        )
        self.page.click("button[name=save_settings]")
        expect(self.page.locator(".alert-success")).to_be_visible()
        user.refresh_from_db()
        self.assertEqual((user.first_name, user.last_name), ("Mia", "Smith"))
        self.assertTrue(user.settings.dashboard_hide_empty)

    def test_the_language_can_be_changed(self):
        user = self.make_user("mia@example.com")
        self.log_in(user)
        self.page.goto("/user/settings/")
        self.fill_form({"language": "fr"})
        self.page.click("button[name=save_settings]")
        user.refresh_from_db()
        self.assertEqual(user.settings.language, "fr")

    @unittest.expectedFailure  # known-issues.md: "Named submit buttons are not sent"
    def test_regenerate_the_old_style_key(self):
        user = self.make_user("mia@example.com")
        self.log_in(user)
        self.page.goto("/user/add-device/")
        before = self.page.locator("samp").first.inner_text()
        self.page.click("button[name=api_key_regenerate]")
        after = self.page.locator("samp").first.inner_text()
        self.assertNotEqual(before, after)
        expect(self.page.locator("[data-qr-code-content]")).to_be_visible()


class EmailChangeTests(E2ETestCase):
    def test_change_the_email_through_a_link_sent_to_the_new_address(self):
        user = self.make_user("mia@example.com")
        self.log_in(user)
        self.page.goto("/user/email/")
        self.fill_form({"email": "new@example.com", "password": PASSWORD})
        self.submit()
        expect(self.page.locator(".alert-success")).to_contain_text("new@example.com")
        user.refresh_from_db()
        self.assertEqual(user.email, "mia@example.com")
        self.page.goto(self.link_in(self.last_mail("new@example.com")))
        self.page.click("button:has-text('Confirm')")
        user.refresh_from_db()
        self.assertEqual(user.email, "new@example.com")
        # The old address is told, and the new one logs in.
        self.assertIn("changed", self.last_mail("mia@example.com").subject)
        self.log_out()
        self.log_in("new@example.com")
        expect(self.page).to_have_url(self.url("/welcome/"))

    def test_the_password_is_needed(self):
        self.log_in(self.make_user("mia@example.com"))
        self.page.goto("/user/email/")
        self.fill_form({"email": "new@example.com", "password": "wrong"})
        self.submit()
        expect(
            self.page.locator(".text-danger, .invalid-feedback").first
        ).to_be_visible()

    def test_an_address_in_use_is_refused(self):
        self.make_user("taken@example.com")
        self.log_in(self.make_user("mia@example.com"))
        self.page.goto("/user/email/")
        self.fill_form({"email": "taken@example.com", "password": PASSWORD})
        self.submit()
        expect(self.page.get_by_text("already in use")).to_be_visible()

    def test_another_account_cannot_use_the_link(self):
        self.log_in(self.make_user("mia@example.com"))
        self.page.goto("/user/email/")
        self.fill_form({"email": "new@example.com", "password": PASSWORD})
        self.submit()
        link = self.link_in(self.last_mail("new@example.com"))
        other = self.new_page()
        self.log_in(self.make_user("other@example.com"), page=other)
        response = other.goto(link)
        self.assertEqual(response.status, 400)


class AccountDeletionTests(E2ETestCase):
    def delete_account(self, page=None, password=PASSWORD):
        page = page or self.page
        page.goto("/user/delete/")
        self.fill_form({"password": password}, page)
        page.click("button.btn-primary[type=submit]")

    def test_deleting_the_account_removes_the_household_alone(self):
        user = self.make_user("mia@example.com")
        household = self.household_of(user)
        self.make_child(household)
        self.log_in(user)
        self.delete_account()
        expect(self.page).to_have_url(self.url("/login/"))
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(Household.objects.filter(pk=household.pk).exists())
        self.log_in("mia@example.com")
        expect(self.page).to_have_url(self.url("/login/"))

    def test_the_password_is_needed(self):
        user = self.make_user("mia@example.com")
        self.log_in(user)
        self.delete_account(password="wrong")
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_the_only_owner_of_a_shared_household_must_hand_over_first(self):
        owner = self.make_user("owner@example.com")
        self.make_user("sam@example.com", "caregiver", self.household_of(owner))
        self.log_in(owner)
        self.page.goto("/user/delete/")
        expect(self.page.get_by_text("only owner")).to_be_visible()
        expect(self.page.locator("input[name=password]")).to_have_count(0)
        self.assertTrue(User.objects.filter(pk=owner.pk).exists())

    def test_a_caregiver_leaving_keeps_the_household(self):
        owner = self.make_user("owner@example.com")
        household = self.household_of(owner)
        sam = self.make_user("sam@example.com", "caregiver", household)
        page = self.new_page()
        self.log_in(sam, page=page)
        self.delete_account(page)
        self.assertFalse(User.objects.filter(pk=sam.pk).exists())
        self.assertTrue(Household.objects.filter(pk=household.pk).exists())

    def test_staff_accounts_cannot_be_deleted_here(self):
        staff = self.make_user("staff@example.com", is_staff=True)
        self.log_in(staff)
        self.page.goto("/user/delete/")
        expect(self.page.get_by_text("cannot be deleted here")).to_be_visible()


class ApiTokenTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user("mia@example.com")
        self.household = self.household_of(self.user)
        self.make_child(self.household)
        self.log_in(self.user)

    def create_token(self, name="Phone"):
        self.page.goto("/user/tokens/")
        self.fill_form({"name": name})
        self.submit()
        return self.page.locator("#new-api-token").inner_text().strip()

    def api(self, key):
        # A clean client: no cookies, only the token.
        return self.playwright.request.new_context(
            base_url=self.live_server_url,
            extra_http_headers={"Authorization": f"Token {key}"},
        )

    def test_create_use_and_revoke_a_token(self):
        key = self.create_token()
        self.assertTrue(key.startswith("nst_"))
        expect(self.page.get_by_text("not shown again")).to_be_visible()
        client = self.api(key)
        response = client.get("/api/children/")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json()["results"][0]["first_name"], "Bea")
        # The list shows it, without the key, and when it was last used.
        self.page.goto("/user/tokens/")
        row = self.page.locator("tr:has-text('Phone')")
        expect(row).to_be_visible()
        self.assertNotIn(key, self.page.content())
        self.assertNotEqual(row.locator("td").nth(3).inner_text().strip(), "—")
        row.locator("button:has-text('Revoke')").click()
        expect(self.page.locator("tr:has-text('Phone')")).to_have_count(0)
        self.assertEqual(client.get("/api/children/").status, 403)
        client.dispose()

    def test_a_token_can_only_see_its_own_household(self):
        other = self.make_user("other@example.com")
        self.make_child(self.household_of(other), "Ben", "Beta")
        client = self.api(self.create_token())
        names = [
            c["first_name"] for c in client.get("/api/children/").json()["results"]
        ]
        self.assertEqual(names, ["Bea"])
        client.dispose()

    def test_several_tokens_are_independent(self):
        first = self.create_token("One")
        second = self.create_token("Two")
        self.page.goto("/user/tokens/")
        self.page.locator("tr:has-text('One') button:has-text('Revoke')").click()
        self.assertEqual(self.api(first).get("/api/children/").status, 403)
        self.assertEqual(self.api(second).get("/api/children/").status, 200)

    def test_the_default_key_is_listed_and_revocable(self):
        key = Token.objects.create(user=self.user).key
        self.page.goto("/user/tokens/")
        row = self.page.locator("tr:has-text('Default key')")
        expect(row).to_be_visible()
        self.assertEqual(self.api(key).get("/api/children/").status, 200)
        row.locator("button:has-text('Revoke')").click()
        self.assertEqual(self.api(key).get("/api/children/").status, 403)

    def test_wrong_tokens_are_rate_limited(self):
        client = self.api("nst_wrong")
        statuses = [client.get("/api/children/").status for _ in range(22)]
        self.assertEqual(statuses[0], 403)
        self.assertEqual(statuses[-1], 429)
        # Even the right token waits.
        self.assertEqual(
            self.api(self.create_token()).get("/api/children/").status, 429
        )

    def test_a_user_cannot_use_another_users_token(self):
        other = self.make_user("other@example.com")
        token, key = ApiToken.issue(other, "theirs")
        self.page.goto("/user/tokens/")
        expect(self.page.locator("tr:has-text('theirs')")).to_have_count(0)
        csrf = self.page.locator("input[name=csrfmiddlewaretoken]").first.input_value()
        response = self.page.request.post(
            self.url(f"/user/tokens/{token.pk}/revoke/"),
            form={"csrfmiddlewaretoken": csrf},
        )
        self.assertEqual(response.status, 404)
        self.assertTrue(ApiToken.objects.filter(pk=token.pk).exists())
