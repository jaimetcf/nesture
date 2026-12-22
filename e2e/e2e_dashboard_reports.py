# -*- coding: utf-8 -*-
"""The dashboards and every report open and draw, with and without data."""

from django.urls import reverse
from django.utils import timezone

from core import models
from e2e.base import E2ETestCase, expect

REPORTS = [
    "report-bmi-change-child",
    "report-diaperchange-amounts-child",
    "report-diaperchange-lifetimes-child",
    "report-diaperchange-types-child",
    "report-diaperchange-intervals-child",
    "report-feeding-amounts-child",
    "report-head-circumference-change-child",
    "report-height-change-child",
    "report-height-change-child-boy",
    "report-height-change-child-girl",
    "report-feeding-duration-child",
    "report-pumping-amounts-child",
    "report-feeding-intervals-child",
    "report-feeding-pattern-child",
    "report-sleep-pattern-child",
    "report-sleep-totals-child",
    "report-temperature-change-child",
    "report-tummy-time-duration-child",
    "report-weight-change-child",
    "report-weight-change-child-boy",
    "report-weight-change-child-girl",
    "report-medication-frequency-child",
    "report-medication-intervals-child",
]


class DataMixin:
    def add_data(self):
        now = timezone.now()
        hour = timezone.timedelta(hours=1)
        c = self.child
        models.Feeding.objects.create(
            child=c,
            start=now - 5 * hour,
            end=now - 5 * hour + hour / 2,
            type="breast milk",
            method="left breast",
            amount=60,
        )
        models.Feeding.objects.create(
            child=c,
            start=now - 2 * hour,
            end=now - 2 * hour + hour / 2,
            type="formula",
            method="bottle",
            amount=90,
        )
        models.Sleep.objects.create(
            child=c, start=now - 9 * hour, end=now - 7 * hour, nap=False
        )
        models.Sleep.objects.create(
            child=c, start=now - 4 * hour, end=now - 3 * hour, nap=True
        )
        models.DiaperChange.objects.create(
            child=c, time=now - hour, wet=True, solid=True, amount=10
        )
        models.DiaperChange.objects.create(
            child=c, time=now - 6 * hour, wet=True, solid=False
        )
        models.TummyTime.objects.create(
            child=c, start=now - 8 * hour, end=now - 8 * hour + hour / 4
        )
        models.Temperature.objects.create(child=c, temperature=37.1, time=now - hour)
        models.Pumping.objects.create(
            child=c, start=now - 6 * hour, end=now - 6 * hour + hour / 2, amount=70
        )
        models.Medication.objects.create(
            child=c, time=now - 3 * hour, name="Vitamin D", dosage=5
        )
        models.Note.objects.create(child=c, note="A dashboard note")
        today = timezone.localdate()
        for days, w in ((40, 4.0), (20, 4.6), (0, 5.1)):
            models.Weight.objects.create(
                child=c, weight=w, date=today - timezone.timedelta(days=days)
            )
            models.Height.objects.create(
                child=c, height=52 + w, date=today - timezone.timedelta(days=days)
            )
            models.HeadCircumference.objects.create(
                child=c,
                head_circumference=35 + w / 3,
                date=today - timezone.timedelta(days=days),
            )
            models.BMI.objects.create(
                child=c, bmi=13 + w / 4, date=today - timezone.timedelta(days=days)
            )


class DashboardTests(DataMixin, E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.household = self.household_of(self.user)
        self.child = self.make_child(self.household)
        self.log_in(self.user)

    def test_the_child_dashboard_shows_the_cards(self):
        self.add_data()
        self.page.goto("/children/bea-smith/dashboard/")
        titles = " ".join(
            self.page.locator(".card-header, .card-title, h2, h3").all_inner_texts()
        )
        for card in (
            "Last Feeding",
            "Last Diaper Change",
            "Last Sleep",
            "Recent Notes",
            "Statistics",
        ):
            self.assertIn(card, titles)
        expect(self.page.get_by_text("A dashboard note").first).to_be_visible()

    def test_the_dashboard_of_all_children(self):
        self.make_child(self.household, "Cal", "Smith")
        self.page.goto("/dashboard/")
        expect(self.page).to_have_url(self.url("/dashboard/"))
        expect(self.page.locator("body")).to_contain_text("Bea Smith")
        expect(self.page.locator("body")).to_contain_text("Cal Smith")

    def test_a_child_without_entries_has_an_empty_dashboard(self):
        response = self.page.goto("/children/bea-smith/dashboard/")
        self.assertEqual(response.status, 200)
        expect(self.page).to_have_title("Dashboard - Bea Smith | Nesture")
        expect(self.page.locator("body")).not_to_contain_text("Server Error")

    def test_the_welcome_page_greets_a_household_without_children(self):
        self.page.goto("/children/bea-smith/delete/")
        self.fill_form({"confirm_name": "Bea Smith"})
        self.page.click("button.btn-danger")
        self.page.goto("/")
        expect(self.page).to_have_url(self.url("/welcome/"))

    def test_the_dashboard_of_another_household_is_not_found(self):
        other = self.make_user("other@example.com")
        child = self.make_child(self.household_of(other), "Ben", "Beta")
        self.assertEqual(
            self.page.goto(f"/children/{child.slug}/dashboard/").status, 404
        )


class ReportTests(DataMixin, E2ETestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.household = self.household_of(self.user)
        self.child = self.make_child(
            self.household,
            birth_date=timezone.localdate() - timezone.timedelta(days=90),
        )
        self.add_data()
        self.log_in(self.user)

    def test_the_report_list_links_every_report(self):
        self.page.goto("/children/bea-smith/reports")
        expect(self.page).to_have_url(self.url("/children/bea-smith/reports"))
        self.assertGreaterEqual(self.page.locator("a[href*='/reports/']").count(), 15)

    def test_every_report_opens_and_most_draw_a_chart(self):
        drawn = []
        for name in REPORTS:
            url = reverse(f"reports:{name}", args=[self.child.slug])
            response = self.page.goto(url)
            self.assertEqual(response.status, 200, url)
            expect(self.page.locator("body")).not_to_contain_text("Server Error")
            # Reports are Plotly charts, drawn by script into the page; with too
            # little data a report says so instead.
            self.page.wait_for_selector(".js-plotly-plot, .bg.rounded-3", timeout=8000)
            if self.page.locator(".js-plotly-plot").count():
                drawn.append(name)
        self.assertGreaterEqual(len(drawn), 12, drawn)

    def test_a_report_of_another_household_is_not_found(self):
        other = self.make_user("other@example.com")
        child = self.make_child(self.household_of(other), "Ben", "Beta")
        url = reverse("reports:report-feeding-amounts-child", args=[child.slug])
        self.assertEqual(self.page.goto(url).status, 404)

    def test_reports_open_for_a_child_without_data(self):
        empty = self.make_child(self.household, "Cal", "Empty")
        for name in REPORTS:
            response = self.page.goto(reverse(f"reports:{name}", args=[empty.slug]))
            self.assertIn(response.status, (200, 404), name)
