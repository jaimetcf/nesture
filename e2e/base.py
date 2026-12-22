# -*- coding: utf-8 -*-
"""
Shared pieces for the end-to-end tests: a real server, a real browser
(Chromium, through Playwright) and helpers to make people and read emails.

Run them with ``python manage.py test e2e --pattern "e2e_*.py"`` (see
docs/contributing/end-to-end-test-plan.md). They are not picked up by the
normal ``manage.py test``.
"""

import os
import re

# Playwright's sync API runs an event loop; Django refuses database access from
# a thread with a running loop unless told it is fine (the tests are sync).
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core import mail
from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from nesture import totp
from nesture.models import Household, Membership

User = get_user_model()
PASSWORD = "a-long-unusual-password-4821"
TIMEOUT = int(os.environ.get("E2E_TIMEOUT_MS", "8000"))
HEADED = os.environ.get("E2E_HEADED", "").lower() in ("1", "true", "yes")
SLOW_MO = int(os.environ.get("E2E_SLOW_MO_MS", "0"))
SCREENSHOTS = os.environ.get("E2E_SCREENSHOT_DIR")

__all__ = ["E2ETestCase", "PASSWORD", "expect", "totp", "timezone"]


# The live server finds static files by their plain names; the production
# storage names them with a hash, which the test server cannot resolve.
PLAIN_STATIC = {
    **settings.STORAGES,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC)
class E2ETestCase(StaticLiveServerTestCase):
    """A browser per test class, a fresh page (and database) per test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=not HEADED, slow_mo=SLOW_MO
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        cache.clear()
        mail.outbox.clear()
        self.contexts = []
        self.page = self.new_page()

    def tearDown(self):
        if SCREENSHOTS and not getattr(
            getattr(self, "_outcome", None), "success", True
        ):
            os.makedirs(SCREENSHOTS, exist_ok=True)
            self.page.screenshot(path=os.path.join(SCREENSHOTS, f"{self.id()}.png"))
        for context in self.contexts:
            context.close()
        super().tearDown()

    # -- browsers ---------------------------------------------------------

    def new_page(self):
        """A page in a new browser context: its own cookies, like another person."""
        context = self.browser.new_context(base_url=self.live_server_url)
        context.set_default_timeout(TIMEOUT)
        self.contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(TIMEOUT)
        page.set_default_navigation_timeout(TIMEOUT)
        return page

    def url(self, path):
        return self.live_server_url + path

    # -- people -----------------------------------------------------------

    def make_user(
        self, email="owner@example.com", role=Membership.OWNER, household=None, **extra
    ):
        user = User.objects.create_user(
            username=email, email=email, password=PASSWORD, **extra
        )
        if household is not False:
            household = household or Household.objects.create(name=f"{email} home")
            Membership.objects.create(user=user, household=household, role=role)
        return user

    def log_in(self, user_or_name, page=None, password=PASSWORD):
        page = page or self.page
        name = getattr(user_or_name, "username", user_or_name)
        page.goto("/login/")
        page.fill("input[name=username]", name)
        page.fill("input[name=password]", password)
        page.click("button[name=login]")
        return page

    def open_user_menu(self, page=None):
        page = page or self.page
        page.click("#nav-user-menu-link")

    def log_out(self, page=None):
        page = page or self.page
        self.open_user_menu(page)
        page.click("button:has-text('Logout')")

    # -- email --------------------------------------------------------------

    def last_mail(self, to=None):
        messages = [m for m in mail.outbox if to is None or to in m.to]
        self.assertTrue(
            messages, f"no email to {to}; outbox: {[m.to for m in mail.outbox]}"
        )
        return messages[-1]

    def link_in(self, message):
        return re.search(r"https?://\S+", message.body).group(0)

    def open_mail_link(self, to, page=None):
        page = page or self.page
        page.goto(self.link_in(self.last_mail(to)))
        return page

    # -- forms --------------------------------------------------------------

    def fill_form(self, data, page=None):
        """Fill fields by name. Strings go in text inputs/textareas, lists and
        ``("select", value)`` choose, ``True``/``False`` set checkboxes."""
        page = page or self.page
        for name, value in data.items():
            field = page.locator(f"[name='{name}']").first
            kind = field.evaluate("e => e.tagName + ':' + (e.type || '')")
            if kind.startswith("SELECT"):
                field.select_option(str(value))
            elif kind.endswith(":checkbox"):
                if field.is_checked() != bool(value):
                    self.press(field)
            elif kind.endswith(":radio"):
                self.press(page.locator(f"[name='{name}'][value='{value}']"))
            elif field.is_visible():
                field.fill(str(value))
            else:
                # Replaced by a rich editor: set the underlying field.
                field.evaluate("(e, v) => { e.value = v; }", str(value))

    def press(self, field):
        """Click a radio button or checkbox. The browser's own widgets are
        often hidden and replaced by styled labels, so click the element itself."""
        if field.is_visible():
            field.click()
        else:
            field.evaluate("e => e.click()")

    def switch_household(self, household, page=None):
        """
        Choose the household the pages are about, with the request the user
        menu sends. (Clicking the menu's button is tested separately: today it
        fails, see known-issues.md.)
        """
        page = page or self.page
        page.goto("/welcome/")
        token = page.locator("input[name=csrfmiddlewaretoken]").first.input_value()
        page.request.post(
            self.url("/household/switch/"),
            form={"csrfmiddlewaretoken": token, "household": str(household.pk)},
        )

    def submit(self, page=None):
        page = page or self.page
        page.locator("form[method=post] button[type=submit].btn-primary").last.click()

    def when(self, minutes_ago=10):
        """A past moment in the format of a ``datetime-local`` input."""
        moment = timezone.localtime() - timezone.timedelta(minutes=minutes_ago)
        return moment.strftime("%Y-%m-%dT%H:%M")

    def choose_child(self, child, page=None):
        """Pick a child in a form (the radio buttons are styled as buttons)."""
        page = page or self.page
        self.press(page.locator(f"input[name=child][value='{child.pk}']"))

    def make_child(self, household, first_name="Bea", last_name="Smith", **extra):
        from core.models import Child

        extra.setdefault(
            "birth_date", timezone.localdate() - timezone.timedelta(days=60)
        )
        return Child.objects.create(
            first_name=first_name, last_name=last_name, household=household, **extra
        )

    def household_of(self, user):
        return user.memberships.first().household

    # -- two-factor ---------------------------------------------------------

    def current_code(self, secret):
        return totp.code_at(secret)

    def toast(self, page=None):
        """The text of the messages shown on the page."""
        page = page or self.page
        return page.locator(".alert").all_inner_texts()
