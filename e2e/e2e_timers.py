# -*- coding: utf-8 -*-
"""Timers: start, use for an entry, restart, edit, delete."""

from core import models
from e2e.base import E2ETestCase, expect


class TimerTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.household = self.household_of(self.user)
        self.child = self.make_child(self.household)
        self.log_in(self.user)

    def test_start_a_named_timer_for_a_child(self):
        self.page.goto("/timers/add/")
        self.choose_child(self.child)
        self.fill_form({"name": "Night feed"})
        self.submit()
        timer = models.Timer.objects.get()
        self.assertEqual(
            (timer.name, timer.child, timer.household),
            ("Night feed", self.child, self.household),
        )
        self.page.goto("/timers/")
        expect(self.page.locator("table a:has-text('Night feed')")).to_be_visible()

    def test_the_quick_timer_button_starts_one(self):
        self.page.set_viewport_size({"width": 500, "height": 800})
        self.page.goto("/children/")
        self.page.locator("button[aria-label='Quick Start Timer']").click(force=True)
        self.assertEqual(models.Timer.objects.count(), 1)
        self.assertEqual(models.Timer.objects.get().household, self.household)

    def test_a_timer_counts_and_offers_entries_to_make(self):
        timer = models.Timer.objects.create(
            name="Nap", child=self.child, household=self.household, user=self.user
        )
        errors = []
        self.page.on("pageerror", lambda e: errors.append(str(e)))
        self.page.on(
            "console", lambda m: errors.append(m.text) if m.type == "error" else None
        )
        self.page.goto(f"/timers/{timer.pk}/")
        expect(self.page.locator("#timer-status")).to_be_visible()
        before = self.page.locator(".timer-seconds").inner_text()
        self.page.wait_for_timeout(2200)
        self.assertNotEqual(
            before, self.page.locator(".timer-seconds").inner_text(), errors
        )
        # Turn it into a sleep entry: the form is filled from the timer.
        self.page.click("#timer-entry-actions a:has-text('Sleep')")
        expect(self.page).to_have_url(
            __import__("re").compile(r"/sleep/add/\?.*timer=")
        )
        self.assertTrue(self.page.input_value("input[name=start]"))
        self.submit()
        self.assertEqual(models.Sleep.objects.count(), 1)

    def test_edit_restart_and_delete_a_timer(self):
        timer = models.Timer.objects.create(
            name="Old", child=self.child, household=self.household, user=self.user
        )
        self.page.goto(f"/timers/{timer.pk}/edit/")
        self.fill_form({"name": "New"})
        self.submit()
        timer.refresh_from_db()
        self.assertEqual(timer.name, "New")
        self.page.goto(f"/timers/{timer.pk}/")
        self.page.click(
            "#timer-actions button:has(.icon-timer), #timer-actions form button"
        )
        self.page.goto(f"/timers/{timer.pk}/delete/")
        self.page.click("button.btn-danger[type=submit]")
        self.assertFalse(models.Timer.objects.exists())

    def test_timers_of_another_household_are_not_found(self):
        other = self.make_user("other@example.com")
        timer = models.Timer.objects.create(
            name="Theirs",
            child=self.make_child(self.household_of(other), "Ben", "Beta"),
            household=self.household_of(other),
            user=other,
        )
        self.assertEqual(self.page.goto(f"/timers/{timer.pk}/").status, 404)
        self.page.goto("/timers/")
        expect(self.page.get_by_text("Theirs")).to_have_count(0)
