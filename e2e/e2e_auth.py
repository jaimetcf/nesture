# -*- coding: utf-8 -*-
"""Logging in and out, password reset and change, lockout."""

from django.test import override_settings

from e2e.base import PASSWORD, E2ETestCase, expect


class LoginTests(E2ETestCase):
    def test_log_in_and_out(self):
        user = self.make_user()
        self.log_in(user)
        expect(self.page).to_have_url(self.url("/welcome/"))
        self.log_out()
        expect(self.page).to_have_url(self.url("/login/"))
        # Logged out: a page that needs a login leads back to the login page.
        self.page.goto("/children/")
        expect(self.page).to_have_url(self.url("/login/?next=/children/"))

    def test_log_in_with_the_email_address_in_any_case(self):
        self.make_user("mia@example.com")
        self.log_in("MIA@Example.com")
        expect(self.page).to_have_url(self.url("/welcome/"))

    def test_a_wrong_password_shows_an_error(self):
        self.make_user()
        self.log_in("owner@example.com", password="wrong-password")
        expect(self.page).to_have_url(self.url("/login/"))
        expect(self.page.locator(".alert, .text-danger").first).to_be_visible()

    def test_after_login_the_page_asked_for_opens(self):
        user = self.make_user()
        self.page.goto("/tags/")
        self.page.fill("input[name=username]", user.username)
        self.page.fill("input[name=password]", PASSWORD)
        self.page.click("button[name=login]")
        expect(self.page).to_have_url(self.url("/tags/"))

    def test_login_page_links(self):
        self.page.goto("/login/")
        expect(self.page.locator("a[name=reset]")).to_be_visible()
        expect(self.page.locator("a[name=signup]")).to_be_visible()
        self.page.click("a[name=reset]")
        expect(self.page).to_have_url(self.url("/reset/"))

    @override_settings(AXES_ENABLED=True)
    def test_too_many_wrong_passwords_lock_the_login(self):
        user = self.make_user()
        for _ in range(6):
            self.log_in(user, password="wrong-password")
        # Even the right password is refused now.
        self.log_in(user)
        expect(self.page).not_to_have_url(self.url("/welcome/"))
        self.page.goto("/welcome/")
        expect(self.page).to_have_url(self.url("/login/?next=/welcome/"))

    def test_the_admin_login_page_uses_the_normal_login(self):
        self.page.goto("/admin/login/")
        expect(self.page).to_have_url(self.url("/login/?next=/admin/"))


class PasswordTests(E2ETestCase):
    def test_reset_a_forgotten_password(self):
        user = self.make_user("mia@example.com")
        self.page.goto("/reset/")
        self.page.fill("input[name=email]", "mia@example.com")
        self.page.click("button[name=reset]")
        expect(self.page).to_have_url(self.url("/reset/done/"))
        self.open_mail_link("mia@example.com")
        new_password = "another-unusual-password-9137"
        self.page.fill("input[name=new_password1]", new_password)
        self.page.fill("input[name=new_password2]", new_password)
        self.page.locator("form button[type=submit]").last.click()
        expect(self.page).to_have_url(self.url("/reset/complete/"))
        self.log_in(user, password=new_password)
        expect(self.page).to_have_url(self.url("/welcome/"))
        # The old password no longer works.
        self.log_out()
        self.log_in(user)
        expect(self.page).to_have_url(self.url("/login/"))

    def test_reset_for_an_unknown_address_looks_the_same(self):
        self.page.goto("/reset/")
        self.page.fill("input[name=email]", "nobody@example.com")
        self.page.click("button[name=reset]")
        expect(self.page).to_have_url(self.url("/reset/done/"))

    def test_change_the_password_while_logged_in(self):
        user = self.make_user()
        self.log_in(user)
        self.page.goto("/user/password/")
        new_password = "another-unusual-password-9137"
        self.fill_form(
            {
                "old_password": PASSWORD,
                "new_password1": new_password,
                "new_password2": new_password,
            }
        )
        self.submit()
        expect(self.page.locator(".alert-success")).to_be_visible()
        self.log_out()
        self.log_in(user, password=new_password)
        expect(self.page).to_have_url(self.url("/welcome/"))

    def test_a_weak_new_password_is_refused(self):
        self.log_in(self.make_user())
        self.page.goto("/user/password/")
        self.fill_form(
            {
                "old_password": PASSWORD,
                "new_password1": "12345",
                "new_password2": "12345",
            }
        )
        self.submit()
        expect(
            self.page.locator(".invalid-feedback, .text-danger, .alert-danger").first
        ).to_be_visible()
