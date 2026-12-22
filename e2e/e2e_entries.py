# -*- coding: utf-8 -*-
"""
Children, tags and every kind of entry: add, list, edit and delete, through
the pages, and the timeline that brings them together.
"""

import unittest

from core import models
from e2e.base import E2ETestCase, expect


class ChildTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.household = self.household_of(self.user)
        self.log_in(self.user)

    def test_add_a_child(self):
        self.page.goto("/children/add/")
        self.fill_form(
            {
                "first_name": "Bea",
                "last_name": "Smith",
                "birth_date": "2025-06-01",
                "birth_time": "08:30",
            }
        )
        self.submit()
        child = models.Child.objects.get()
        self.assertEqual((child.first_name, child.household), ("Bea", self.household))
        self.assertEqual(child.slug, "bea-smith")
        expect(self.page).to_have_url(self.url("/children/"))
        self.page.goto("/children/bea-smith/dashboard/")
        expect(self.page.get_by_text("Bea Smith").first).to_be_visible()

    def test_the_children_list_and_the_child_page(self):
        self.make_child(self.household, "Bea", "Smith")
        self.make_child(self.household, "Cal", "Smith")
        self.page.goto("/children/")
        expect(self.page.locator("a:text-is('Bea')")).to_be_visible()
        expect(self.page.locator("a:text-is('Cal')")).to_be_visible()
        self.page.locator("a:text-is('Bea')").click()
        expect(self.page).to_have_url(self.url("/children/bea-smith/"))

    def test_search_the_children_list(self):
        self.make_child(self.household, "Bea", "Smith")
        self.make_child(self.household, "Cal", "Jones")
        self.page.goto("/children/?last_name=Jones")
        expect(self.page.locator("a:text-is('Cal')")).to_be_visible()
        expect(self.page.locator("a:text-is('Bea')")).to_have_count(0)

    def test_edit_a_child(self):
        self.make_child(self.household)
        self.page.goto("/children/bea-smith/edit/")
        self.fill_form({"first_name": "Beatrice"})
        self.submit()
        self.assertEqual(models.Child.objects.get().first_name, "Beatrice")

    def test_delete_a_child_needs_the_name_and_removes_the_entries(self):
        child = self.make_child(self.household)
        models.Note.objects.create(child=child, note="gone with the child")
        self.page.goto("/children/bea-smith/delete/")
        self.fill_form({"confirm_name": "wrong name"})
        self.page.click("button.btn-danger")
        self.assertTrue(models.Child.objects.exists())
        self.fill_form({"confirm_name": "Bea Smith"})
        self.page.click("button.btn-danger")
        self.assertFalse(models.Child.objects.exists())
        self.assertFalse(models.Note.objects.exists())

    def test_two_households_can_have_a_child_with_the_same_name(self):
        other = self.make_user("other@example.com")
        self.make_child(self.household_of(other))
        self.page.goto("/children/add/")
        self.fill_form(
            {"first_name": "Bea", "last_name": "Smith", "birth_date": "2025-06-01"}
        )
        self.submit()
        self.assertEqual(models.Child.objects.filter(first_name="Bea").count(), 2)
        expect(self.page).to_have_url(self.url("/children/"))

    @unittest.expectedFailure  # known-issues.md: "A child can be born in the future"
    def test_a_birth_date_in_the_future_is_refused(self):
        self.page.goto("/children/add/")
        self.fill_form({"first_name": "Bea", "birth_date": "2999-01-01"})
        self.submit()
        self.assertFalse(models.Child.objects.exists())


class TagTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.log_in(self.user)

    def test_add_edit_and_delete_a_tag(self):
        self.page.goto("/tags/add/")
        self.fill_form({"name": "fever", "color": "#ff0000"})
        self.submit()
        tag = models.Tag.objects.get()
        self.assertEqual(tag.household, self.household_of(self.user))
        self.page.goto("/tags/")
        expect(self.page.get_by_text("fever")).to_be_visible()
        self.page.goto(f"/tags/{tag.slug}/")
        expect(self.page.get_by_text("fever").first).to_be_visible()
        self.page.goto(f"/tags/{tag.slug}/edit")
        self.fill_form({"name": "high fever"})
        self.submit()
        self.assertEqual(models.Tag.objects.get().name, "high fever")
        self.page.goto(f"/tags/{models.Tag.objects.get().slug}/delete/")
        self.page.click("button.btn-danger")
        self.assertFalse(models.Tag.objects.exists())

    def test_a_tag_name_is_unique_inside_the_household_only(self):
        other = self.make_user("other@example.com")
        models.Tag.objects.create(name="fever", household=self.household_of(other))
        self.page.goto("/tags/add/")
        self.fill_form({"name": "fever", "color": "#00ff00"})
        self.submit()
        self.assertEqual(models.Tag.objects.filter(name="fever").count(), 2)
        self.page.goto("/tags/add/")
        self.fill_form({"name": "fever", "color": "#00ff00"})
        self.submit()
        self.assertEqual(models.Tag.objects.filter(name="fever").count(), 2)

    def test_tag_an_entry(self):
        child = self.make_child(self.household_of(self.user))
        tag = models.Tag.objects.create(
            name="fever", household=self.household_of(self.user)
        )
        self.page.goto("/notes/add/")
        self.choose_child(child)
        self.fill_form({"note": "warm", "time": self.when(5), "tags": "fever"})
        self.submit()
        note = models.Note.objects.get()
        self.assertEqual(list(note.tags.names()), ["fever"])
        self.assertEqual(note.tags.get().household, self.household_of(self.user))
        self.page.goto("/notes/")
        expect(self.page.locator("table")).to_contain_text("fever")


# What each kind of entry needs: (label, add page, list page, model, form values,
# the field to change when editing, and the new value).
def feeding(self):
    return {
        "type": "breast milk",
        "method": "left breast",
        "start": self.when(40),
        "end": self.when(20),
    }


def bottle(self):
    return {"type": "formula", "start": self.when(40), "amount": "90"}


ENTRIES = [
    ("feeding", "/feedings/add/", "/feedings/", models.Feeding, feeding, "notes"),
    (
        "bottle-feeding",
        "/feedings/bottle/add/",
        "/feedings/",
        models.Feeding,
        bottle,
        "notes",
    ),
    (
        "diaper-change",
        "/changes/add/",
        "/changes/",
        models.DiaperChange,
        lambda self: {"time": self.when(15), "wet": True, "solid": True},
        "notes",
    ),
    (
        "sleep",
        "/sleep/add/",
        "/sleep/",
        models.Sleep,
        lambda self: {"start": self.when(120), "end": self.when(60), "nap": True},
        "notes",
    ),
    (
        "tummy-time",
        "/tummy-time/add/",
        "/tummy-time/",
        models.TummyTime,
        lambda self: {
            "start": self.when(30),
            "end": self.when(20),
            "milestone": "lifted head",
        },
        "milestone",
    ),
    (
        "temperature",
        "/temperature/add/",
        "/temperature/",
        models.Temperature,
        lambda self: {"temperature": "37.2", "time": self.when(10)},
        "notes",
    ),
    (
        "weight",
        "/weight/add/",
        "/weight/",
        models.Weight,
        lambda self: {"weight": "4.5", "date": self.when(0)[:10]},
        "notes",
    ),
    (
        "height",
        "/height/add/",
        "/height/",
        models.Height,
        lambda self: {"height": "55.5", "date": self.when(0)[:10]},
        "notes",
    ),
    (
        "head-circumference",
        "/head-circumference/add/",
        "/head-circumference/",
        models.HeadCircumference,
        lambda self: {"head_circumference": "38.2", "date": self.when(0)[:10]},
        "notes",
    ),
    (
        "bmi",
        "/bmi/add/",
        "/bmi/",
        models.BMI,
        lambda self: {"bmi": "14.8", "date": self.when(0)[:10]},
        "notes",
    ),
    (
        "medication",
        "/medication/add/",
        "/medication/",
        models.Medication,
        lambda self: {"time": self.when(10), "name": "Vitamin D", "dosage": "5"},
        "notes",
    ),
    (
        "pumping",
        "/pumping/add/",
        "/pumping/",
        models.Pumping,
        lambda self: {"start": self.when(40), "end": self.when(20), "amount": "80"},
        "notes",
    ),
    (
        "note",
        "/notes/add/",
        "/notes/",
        models.Note,
        lambda self: {"note": "Slept well", "time": self.when(5)},
        "note",
    ),
]


class EntryTests(E2ETestCase):
    """Each kind of entry: add, see in the list, edit, delete."""

    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.household = self.household_of(self.user)
        self.child = self.make_child(self.household)
        self.log_in(self.user)


def _make_entry_test(label, add_url, list_url, model, values, change):
    def test(self):
        # Add.
        self.page.goto(add_url)
        self.choose_child(self.child)
        self.fill_form(values(self))
        self.submit()
        self.assertEqual(model.objects.count(), 1, f"{label} was not saved")
        entry = model.objects.get()
        self.assertEqual(entry.child, self.child)
        # It is in the list, with edit and delete.
        self.page.goto(list_url)
        expect(self.page.locator("table tbody tr")).to_have_count(1)
        # Edit.
        self.page.goto(
            self.page.locator("table tbody a.btn-primary").first.get_attribute("href")
        )
        self.fill_form({change: "changed by the test"})
        self.submit()
        entry.refresh_from_db()
        self.assertEqual(getattr(entry, change), "changed by the test")
        # Delete.
        self.page.goto(list_url)
        self.page.goto(
            self.page.locator("table tbody a.btn-danger").first.get_attribute("href")
        )
        self.page.click("button.btn-danger[type=submit]")
        self.assertEqual(model.objects.count(), 0)

    test.__name__ = f"test_{label.replace('-', '_')}_add_list_edit_delete"
    return test


for _entry in ENTRIES:
    _test = _make_entry_test(*_entry)
    setattr(EntryTests, _test.__name__, _test)


class EntryFormTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.household = self.household_of(self.user)
        self.child = self.make_child(self.household)
        self.log_in(self.user)

    def test_an_entry_in_the_future_is_refused(self):
        self.page.goto("/temperature/add/")
        self.choose_child(self.child)
        self.fill_form({"temperature": "37", "time": self.when(-60 * 24)})
        self.submit()
        self.assertFalse(models.Temperature.objects.exists())
        expect(self.page.get_by_text("can not be in the future")).to_be_visible()

    @unittest.expectedFailure  # known-issues.md: "A note can be dated in the future"
    def test_a_note_in_the_future_is_refused(self):
        self.page.goto("/notes/add/")
        self.choose_child(self.child)
        self.fill_form({"note": "from tomorrow", "time": self.when(-60 * 24)})
        self.submit()
        self.assertFalse(models.Note.objects.exists())

    def test_a_feeding_that_ends_before_it_starts_is_refused(self):
        self.page.goto("/feedings/add/")
        self.choose_child(self.child)
        self.fill_form(
            {
                "type": "breast milk",
                "method": "left breast",
                "start": self.when(10),
                "end": self.when(30),
            }
        )
        self.submit()
        self.assertFalse(models.Feeding.objects.exists())

    def test_overlapping_sleep_is_refused(self):
        self.page.goto("/sleep/add/")
        self.choose_child(self.child)
        self.fill_form({"start": self.when(120), "end": self.when(60)})
        self.submit()
        self.page.goto("/sleep/add/")
        self.choose_child(self.child)
        self.fill_form({"start": self.when(100), "end": self.when(50)})
        self.submit()
        self.assertEqual(models.Sleep.objects.count(), 1)

    def test_the_quick_add_menu_offers_every_entry_type(self):
        self.page.set_viewport_size({"width": 500, "height": 800})
        self.page.goto("/children/")
        for path in (
            "/changes/add/",
            "/feedings/add/",
            "/medication/add/",
            "/notes/add/",
        ):
            expect(
                self.page.locator(f".dropdown-menu a[href='{path}']").first
            ).to_be_attached()

    def test_filter_a_list_by_child(self):
        other = self.make_child(self.household, "Cal", "Smith")
        models.Note.objects.create(child=self.child, note="about Bea")
        models.Note.objects.create(child=other, note="about Cal")
        self.page.goto(f"/notes/?child={other.pk}")
        expect(self.page.get_by_text("about Cal")).to_be_visible()
        expect(self.page.get_by_text("about Bea")).to_have_count(0)

    def test_the_timeline_shows_entries_of_every_kind(self):
        models.Note.objects.create(child=self.child, note="a timeline note")
        models.Feeding.objects.create(
            child=self.child,
            start=self.user.date_joined,
            end=self.user.date_joined,
            type="breast milk",
            method="left breast",
        )
        models.Temperature.objects.create(
            child=self.child, temperature=37, time=self.user.date_joined
        )
        self.page.goto("/timeline/")
        expect(self.page.get_by_text("a timeline note")).to_be_visible()
        self.assertGreaterEqual(
            self.page.locator(".timeline-item, .card, .timeline li").count(), 3
        )
