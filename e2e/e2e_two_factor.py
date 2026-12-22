# -*- coding: utf-8 -*-
"""Two-factor login: setup, login with a code or a recovery code, turning it off."""

from django.test import override_settings

from e2e.base import PASSWORD, E2ETestCase, expect
from nesture import totp
from nesture.models import TotpDevice


class TwoFactorTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user("mia@example.com")

    def set_up_two_factor(self, page=None):
        page = page or self.page
        page.goto("/user/two-factor/setup/")
        expect(page.locator("svg").first).to_be_visible()  # the QR code
        secret = page.locator("samp").first.inner_text().strip()
        page.fill("input[name=code]", totp.code_at(secret))
        self.submit(page)
        expect(page.get_by_text("Recovery codes").first).to_be_visible()
        codes = [c.strip() for c in page.locator("samp").all_inner_texts()]
        return secret, codes

    def log_in_with_code(self, code, page=None, username="mia@example.com"):
        page = page or self.page
        self.log_in(username, page=page)
        expect(page).to_have_url(self.url("/login/verify/"))
        page.fill("input[name=code]", code)
        self.submit(page)

    def test_set_up_and_log_in_with_a_code(self):
        self.log_in(self.user)
        secret, codes = self.set_up_two_factor()
        self.assertEqual(len(codes), 8)
        self.log_out()
        other = self.new_page()
        # A code of a later time step than the one used for setup.
        counter = TotpDevice.objects.get().last_counter + 1
        self.log_in_with_code(totp._code(secret, counter), page=other)
        expect(other).to_have_url(self.url("/welcome/"))

    def test_a_wrong_code_does_not_log_in(self):
        self.log_in(self.user)
        self.set_up_two_factor()
        other = self.new_page()
        self.log_in_with_code("000000", page=other)
        expect(other).to_have_url(self.url("/login/verify/"))
        other.goto("/welcome/")
        expect(other).to_have_url(self.url("/login/?next=/welcome/"))

    def test_a_recovery_code_works_once(self):
        self.log_in(self.user)
        _, codes = self.set_up_two_factor()
        self.log_out()
        first = self.new_page()
        self.log_in_with_code(codes[0], page=first)
        expect(first).to_have_url(self.url("/welcome/"))
        second = self.new_page()
        self.log_in_with_code(codes[0], page=second)
        expect(second).to_have_url(self.url("/login/verify/"))

    def test_the_login_can_be_abandoned(self):
        self.log_in(self.user)
        self.set_up_two_factor()
        other = self.new_page()
        self.log_in("mia@example.com", page=other)
        other.click("text=Cancel")
        expect(other).to_have_url(self.url("/login/"))

    def test_turn_it_off_with_password_and_code(self):
        self.log_in(self.user)
        secret, _ = self.set_up_two_factor()
        self.page.goto("/user/two-factor/")
        counter = TotpDevice.objects.get().last_counter + 1
        self.fill_form({"password": PASSWORD, "code": totp._code(secret, counter)})
        self.page.click("button:has-text('Turn off')")
        expect(self.page.get_by_text("Two-factor login is off")).to_be_visible()
        self.assertFalse(TotpDevice.objects.exists())

    def test_new_recovery_codes(self):
        self.log_in(self.user)
        secret, old = self.set_up_two_factor()
        self.page.goto("/user/two-factor/")
        counter = TotpDevice.objects.get().last_counter + 1
        self.fill_form({"password": PASSWORD, "code": totp._code(secret, counter)})
        self.page.click("button:has-text('New recovery codes')")
        new = [c.strip() for c in self.page.locator("samp").all_inner_texts()]
        self.assertEqual(len(new), 8)
        self.assertFalse(set(new) & set(old))

    def test_the_status_page_offers_setup_when_off(self):
        self.log_in(self.user)
        self.page.goto("/user/two-factor/")
        self.page.click("text=Set up")
        expect(self.page).to_have_url(self.url("/user/two-factor/setup/"))

    @override_settings(REQUIRE_2FA_FOR_STAFF=True)
    def test_staff_must_set_it_up_before_anything_else(self):
        staff = self.make_user("staff@example.com", is_staff=True)
        self.log_in(staff)
        self.page.goto("/children/")
        expect(self.page).to_have_url(self.url("/user/two-factor/setup/"))
        self.page.goto("/admin/")
        expect(self.page).to_have_url(self.url("/user/two-factor/setup/"))
        self.set_up_two_factor()
        self.page.goto("/children/")
        expect(self.page).to_have_url(self.url("/children/"))
        # And staff cannot turn it off again.
        self.page.goto("/user/two-factor/")
        expect(self.page.get_by_text("required for staff")).to_be_visible()
        expect(self.page.locator("button:has-text('Turn off')")).to_have_count(0)
