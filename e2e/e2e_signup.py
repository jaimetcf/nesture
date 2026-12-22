# -*- coding: utf-8 -*-
"""Signing up with a verified email address, and starting to use the app."""

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings

from core.models import Child, Note
from e2e.base import PASSWORD, E2ETestCase, expect
from nesture.models import Household

User = get_user_model()


class SignUpTests(E2ETestCase):
    def start(self, email="mia@example.com", name="Mia", household="The Smiths"):
        self.page.goto("/signup/")
        self.fill_form({"name": name, "email": email, "household_name": household})
        self.submit()

    def finish(self, password=PASSWORD):
        self.fill_form({"password1": password, "password2": password})
        self.submit()

    def test_a_new_family_signs_up_and_logs_an_entry(self):
        self.start()
        expect(self.page).to_have_url(self.url("/signup/sent/"))
        # No account yet: only the link in the email creates it.
        self.assertFalse(User.objects.filter(email="mia@example.com").exists())
        self.open_mail_link("mia@example.com")
        self.finish()
        expect(self.page).to_have_url(self.url("/welcome/"))
        household = Household.objects.get(name="The Smiths")
        self.assertEqual(household.memberships.get().role, "owner")
        # Add the first child, then a note, with no one's help.
        self.page.goto("/children/add/")
        self.fill_form(
            {"first_name": "Bea", "last_name": "Smith", "birth_date": "2025-06-01"}
        )
        self.submit()
        child = Child.objects.get(first_name="Bea")
        self.assertEqual(child.household, household)
        self.page.goto("/notes/add/")
        self.choose_child(child)
        self.fill_form({"note": "First night through", "time": self.when(5)})
        self.submit()
        self.assertEqual(Note.objects.get().note, "First night through")
        self.page.goto("/notes/")
        expect(self.page.get_by_text("First night through")).to_be_visible()

    def test_sign_up_is_linked_from_the_login_page(self):
        self.page.goto("/login/")
        self.page.click("a[name=signup]")
        expect(self.page).to_have_url(self.url("/signup/"))

    def test_an_address_with_an_account_gets_the_same_page_and_a_different_email(self):
        self.make_user("mia@example.com")
        self.start()
        expect(self.page).to_have_url(self.url("/signup/sent/"))
        self.assertIn("already have", self.last_mail("mia@example.com").subject)
        self.assertEqual(User.objects.filter(email="mia@example.com").count(), 1)

    def test_a_weak_password_is_refused_and_a_good_one_accepted(self):
        self.start()
        self.open_mail_link("mia@example.com")
        self.finish(password="12345")
        expect(self.page.locator(".text-danger").first).to_be_visible()
        self.assertFalse(User.objects.filter(email="mia@example.com").exists())
        self.finish()
        expect(self.page).to_have_url(self.url("/welcome/"))

    def test_mismatching_passwords_are_refused(self):
        self.start()
        self.open_mail_link("mia@example.com")
        self.fill_form({"password1": PASSWORD, "password2": PASSWORD + "x"})
        self.submit()
        expect(self.page.locator(".text-danger").first).to_be_visible()

    def test_a_broken_link_says_so(self):
        self.page.goto("/signup/verify/not-a-real-token/")
        expect(self.page.get_by_text("not valid or has expired")).to_be_visible()
        self.page.click("text=Start again")
        expect(self.page).to_have_url(self.url("/signup/"))

    def test_the_link_works_once(self):
        self.start()
        link = self.link_in(self.last_mail("mia@example.com"))
        self.page.goto(link)
        self.finish()
        other = self.new_page()
        other.goto(link)
        self.fill_form({"password1": PASSWORD, "password2": PASSWORD}, other)
        self.submit(other)
        expect(other).to_have_url(self.url("/login/"))
        self.assertEqual(User.objects.filter(email="mia@example.com").count(), 1)

    def test_required_fields(self):
        self.page.goto("/signup/")
        self.submit()
        # The browser stops an empty form.
        expect(self.page).to_have_url(self.url("/signup/"))
        self.assertEqual(len(mail.outbox), 0)

    def test_a_new_account_can_log_in_again_later(self):
        self.start()
        self.open_mail_link("mia@example.com")
        self.finish()
        self.log_out()
        self.log_in("mia@example.com")
        expect(self.page).to_have_url(self.url("/welcome/"))

    def test_sign_up_is_rate_limited(self):
        for number in range(5):
            self.start(email=f"p{number}@example.com")
            expect(self.page).to_have_url(self.url("/signup/sent/"))
        self.start(email="p9@example.com")
        expect(self.page.get_by_text("Too many attempts")).to_be_visible()


@override_settings(SIGNUP_ENABLED=False)
class SignUpOffTests(E2ETestCase):
    def test_no_sign_up_when_it_is_switched_off(self):
        response = self.page.goto("/signup/")
        self.assertEqual(response.status, 404)
        self.page.goto("/login/")
        expect(self.page.locator("a[name=signup]")).to_have_count(0)
