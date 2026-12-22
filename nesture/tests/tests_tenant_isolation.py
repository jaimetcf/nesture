# -*- coding: utf-8 -*-
"""
Cross-household tests.

Two households, each with one of everything. A user of the first household
tries every page and every API endpoint against the second household's data and
must find nothing: lists do not show it, and anything that names it is 404.

`test_every_route_is_covered` fails when a route is added that is neither
exercised here nor listed, with a reason, as exempt. That is what keeps the
suite complete as the application grows.
"""

import datetime
import io

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import Client as HttpClient
from django.test import TestCase, override_settings
from django.urls import get_resolver, reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from core import models
from nesture.models import Household, Membership
from nesture.tenancy import API_HEADER
from webhooks.models import WebhookEndpoint, WebhookEvent

# Entry types: URL name prefix, model, API basename.
ENTRIES = [
    ("bmi", models.BMI, "bmi"),
    ("diaperchange", models.DiaperChange, "diaperchange"),
    ("feeding", models.Feeding, "feeding"),
    ("head-circumference", models.HeadCircumference, "headcircumference"),
    ("height", models.Height, "height"),
    ("medication", models.Medication, "medication"),
    ("note", models.Note, "note"),
    ("pumping", models.Pumping, "pumping"),
    ("sleep", models.Sleep, "sleep"),
    ("temperature", models.Temperature, "temperature"),
    ("tummytime", models.TummyTime, "tummytime"),
    ("weight", models.Weight, "weight"),
]

# Routes (by namespaced URL name) this module exercises, and routes that are
# deliberately not household data, with the reason.
EXEMPT_ROUTES = {
    # Not tenant data.
    "nesture:login": "authentication",
    "nesture:logout": "authentication",
    "nesture:password_reset": "authentication",
    "nesture:password_reset_confirm": "authentication",
    "nesture:password_reset_done": "authentication",
    "nesture:password_reset_complete": "authentication",
    "nesture:root-router": "redirect only",
    "nesture:welcome": "static page",
    "nesture:user-password": "own account",
    "nesture:user-settings": "own account",
    "nesture:user-add-device": "own account",
    "nesture:household-switch": "tested in test_switching_household",
    "nesture:household-settings": "tested in test_household_settings_are_per_household",
    "nesture:login-verify": "accounts, tested in tests_accounts.py",
    "nesture:signup": "accounts, tested in tests_accounts.py",
    "nesture:signup-sent": "accounts, tested in tests_accounts.py",
    "nesture:signup-verify": "accounts, tested in tests_accounts.py",
    "nesture:members": "accounts, tested in tests_accounts.py",
    "nesture:member-role": "accounts, tested in tests_accounts.py",
    "nesture:member-remove": "accounts, tested in tests_accounts.py",
    "nesture:invitation-resend": "accounts, tested in tests_accounts.py",
    "nesture:invitation-revoke": "accounts, tested in tests_accounts.py",
    "nesture:household-leave": "accounts, tested in tests_accounts.py",
    "nesture:invitation-accept": "accounts, tested in tests_accounts.py",
    "nesture:email-change": "accounts, tested in tests_accounts.py",
    "nesture:email-change-confirm": "accounts, tested in tests_accounts.py",
    "nesture:user-delete-account": "accounts, tested in tests_accounts.py",
    "nesture:tokens": "accounts, tested in tests_accounts.py",
    "nesture:token-revoke": "accounts, tested in tests_accounts.py",
    "nesture:token-revoke-default": "accounts, tested in tests_accounts.py",
    "nesture:two-factor": "accounts, tested in tests_accounts.py",
    "nesture:two-factor-setup": "accounts, tested in tests_accounts.py",
    "nesture:two-factor-disable": "accounts, tested in tests_accounts.py",
    "nesture:two-factor-recovery": "accounts, tested in tests_accounts.py",
    "media": "tested in test_uploaded_files_follow_the_household",
    "api:rest_framework:login": "DRF browsable API sign-in",
    "api:rest_framework:logout": "DRF browsable API sign-out",
    # Platform staff only: the user list is every user of the installation.
    "nesture:user-list": "staff only, tested in test_staff_pages_are_closed_to_members",
    "nesture:user-add": "staff only, tested in test_staff_pages_are_closed_to_members",
    "nesture:user-update": "staff only, tested in test_staff_pages_are_closed_to_members",
    "nesture:user-unlock": "staff only, tested in test_staff_pages_are_closed_to_members",
    "nesture:user-delete": "staff only, tested in test_staff_pages_are_closed_to_members",
    # Generated and meta endpoints.
    "api:api-root": "index of links",
    "api:openapi-schema": "schema, no data",
    "api:profile": "own account",
}


def png():
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
    return buffer.getvalue()


class World:
    """One household with its people and one row of everything."""

    def __init__(self, name, key):
        self.key = key
        self.household = Household.objects.create(name=name)
        User = get_user_model()
        self.owner = User.objects.create_user(f"{key}-owner", password="pw")
        self.owner.is_superuser = True  # has every Django permission
        self.owner.save()
        Membership.objects.create(
            user=self.owner, household=self.household, role=Membership.OWNER
        )
        self.reader = User.objects.create_user(f"{key}-reader", password="pw")
        self.reader.is_superuser = True
        self.reader.save()
        Membership.objects.create(
            user=self.reader, household=self.household, role=Membership.READ_ONLY
        )
        self.build()

    def build(self):
        key, h = self.key, self.household
        self.tag = models.Tag.objects.create(household=h, name=f"{key}-tag")
        self.child = models.Child.objects.create(
            household=h,
            first_name=f"{key.title()}Kid",
            last_name="Family",
            birth_date=datetime.date(2020, 1, 1),
        )
        self.second_child = models.Child.objects.create(
            household=h,
            first_name=f"{key.title()}Sibling",
            last_name="Family",
            birth_date=datetime.date(2021, 1, 1),
        )
        now = timezone.now()
        start, end = now - datetime.timedelta(hours=3), now - datetime.timedelta(
            hours=2
        )
        today = timezone.localdate()
        c = self.child
        self.entries = {
            "bmi": models.BMI.objects.create(child=c, bmi=17.5, date=today),
            "diaperchange": models.DiaperChange.objects.create(
                child=c, time=start, wet=True, solid=False
            ),
            "feeding": models.Feeding.objects.create(
                child=c, start=start, end=end, type="formula", method="bottle"
            ),
            "head-circumference": models.HeadCircumference.objects.create(
                child=c, head_circumference=40.0, date=today
            ),
            "height": models.Height.objects.create(child=c, height=70.0, date=today),
            "medication": models.Medication.objects.create(
                child=c, name=f"{key}-medicine", time=start
            ),
            "note": models.Note.objects.create(
                child=c, note=f"{key}-private-note", time=start
            ),
            "pumping": models.Pumping.objects.create(
                child=c, amount=5.0, start=start, end=end
            ),
            "sleep": models.Sleep.objects.create(child=c, start=start, end=end),
            "temperature": models.Temperature.objects.create(
                child=c, temperature=37.0, time=start
            ),
            "tummytime": models.TummyTime.objects.create(child=c, start=start, end=end),
            "weight": models.Weight.objects.create(child=c, weight=8.0, date=today),
        }
        for entry in self.entries.values():
            entry.tags.add(self.tag)
        self.timer = models.Timer.objects.create(
            household=h, user=self.owner, child=c, name=f"{key}-timer"
        )
        self.appdata = models.AppData.objects.create(
            child=c, app="phone", key=f"{key}-setting", value={"secret": key}
        )
        self.endpoint = WebhookEndpoint.objects.create(
            household=h, name=f"{key}-hook", url=f"https://{key}.example.com/hook"
        )


class IsolationTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = World("Alpha household", "alpha")
        cls.b = World("Beta household", "beta")

    def web(self, user):
        client = HttpClient()
        client.force_login(user)
        return client

    def api(self, user, household=None):
        client = APIClient()
        client.force_authenticate(user)
        if household is not None:
            client.credentials(
                **{"HTTP_" + API_HEADER.upper().replace("-", "_"): str(household.pk)}
            )
        return client


class WebIsolationTests(IsolationTestCase):
    def assert_not_reachable(self, client, url, method="get", data=None):
        response = getattr(client, method)(url, data or {})
        self.assertIn(
            response.status_code,
            # 405: the view does not take that method at all.
            (403, 404, 405),
            f"{method.upper()} {url} gave {response.status_code}",
        )

    def test_lists_show_only_the_own_household(self):
        client = self.web(self.a.owner)
        for name in (
            "bmi-list",
            "diaperchange-list",
            "feeding-list",
            "head-circumference-list",
            "height-list",
            "medication-list",
            "note-list",
            "pumping-list",
            "sleep-list",
            "temperature-list",
            "tummytime-list",
            "weight-list",
            "child-list",
            "tag-list",
            "timer-list",
            "timeline",
        ):
            with self.subTest(page=name):
                response = client.get(reverse(f"core:{name}"), follow=True)
                self.assertEqual(response.status_code, 200)
                content = response.content.decode()
                self.assertNotIn("beta", content.lower().replace("alpha", ""))
                self.assertNotIn("BetaKid", content)

    def test_dashboard_and_timeline_show_only_the_own_household(self):
        client = self.web(self.a.owner)
        for url in (
            reverse("dashboard:dashboard"),
            reverse("core:timeline"),
            reverse("dashboard:dashboard-child", args=[self.a.child.slug]),
            reverse("core:child", args=[self.a.child.slug]),
        ):
            with self.subTest(url=url):
                response = client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("beta", response.content.decode().lower())

    def test_other_households_objects_are_not_found(self):
        client = self.web(self.a.owner)
        b = self.b
        for prefix, model, _ in ENTRIES:
            for suffix in ("update", "delete"):
                with self.subTest(entry=prefix, page=suffix):
                    url = reverse(
                        f"core:{prefix}-{suffix}", args=[b.entries[prefix].pk]
                    )
                    self.assert_not_reachable(client, url)
                    self.assert_not_reachable(client, url, "post", {"x": "y"})
            self.assertTrue(model.objects.filter(pk=b.entries[prefix].pk).exists())
        for name in ("timer-detail", "timer-update", "timer-delete", "timer-restart"):
            with self.subTest(page=name):
                url = reverse(f"core:{name}", args=[b.timer.pk])
                self.assert_not_reachable(client, url)
                self.assert_not_reachable(client, url, "post")
        for name in ("child", "child-update", "child-delete"):
            with self.subTest(page=name):
                url = reverse(f"core:{name}", args=[b.child.slug])
                self.assert_not_reachable(client, url)
                self.assert_not_reachable(
                    client, url, "post", {"confirm_name": str(b.child)}
                )
        for name in ("tag-detail", "tag-update", "tag-delete"):
            with self.subTest(page=name):
                url = reverse(f"core:{name}", args=[b.tag.slug])
                self.assert_not_reachable(client, url)
        self.assertTrue(models.Child.objects.filter(pk=b.child.pk).exists())
        self.assertTrue(models.Tag.objects.filter(pk=b.tag.pk).exists())
        self.assertTrue(models.Timer.objects.filter(pk=b.timer.pk).exists())

    def test_reports_and_dashboards_of_other_children_are_not_found(self):
        client = self.web(self.a.owner)
        slug = self.b.child.slug
        names = [
            name
            for name in self.route_names()
            if name.startswith("reports:") or name == "dashboard:dashboard-child"
        ]
        self.assertGreater(len(names), 20)
        for name in names:
            with self.subTest(route=name):
                self.assert_not_reachable(client, reverse(name, args=[slug]))

    def test_the_own_reports_still_work(self):
        client = self.web(self.a.owner)
        names = [n for n in self.route_names() if n.startswith("reports:")]
        for name in names:
            with self.subTest(route=name):
                response = client.get(reverse(name, args=[self.a.child.slug]))
                self.assertEqual(response.status_code, 200)

    def test_forms_offer_and_accept_only_the_own_households_children(self):
        client = self.web(self.a.owner)
        for prefix, model, _ in ENTRIES:
            with self.subTest(entry=prefix):
                url = reverse(f"core:{prefix}-add")
                response = client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "BetaKid")
                field = response.context["form"].fields["child"]
                self.assertNotIn(self.b.child, list(field.queryset))
                # A child of the other household is not a valid choice.
                count = model.objects.count()
                response = client.post(url, {"child": self.b.child.pk})
                self.assertEqual(response.status_code, 200)
                self.assertIn("child", response.context["form"].errors)
                self.assertEqual(model.objects.count(), count)

    def test_a_timer_form_cannot_attach_another_households_child(self):
        client = self.web(self.a.owner)
        response = client.post(
            reverse("core:timer-add"), {"child": self.b.child.pk, "name": "x"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(models.Timer.objects.filter(name="x").exists())

    def test_a_timer_of_another_household_cannot_be_consumed(self):
        client = self.web(self.a.owner)
        count = models.Sleep.objects.count()
        start = timezone.now() - datetime.timedelta(hours=1)
        response = client.post(
            reverse("core:sleep-add") + f"?timer={self.b.timer.pk}",
            {
                "child": self.a.child.pk,
                "start": start.isoformat(),
                "end": timezone.now().isoformat(),
            },
        )
        self.assertNotEqual(response.status_code, 302)
        self.assertEqual(models.Sleep.objects.count(), count)
        self.assertTrue(models.Timer.objects.filter(pk=self.b.timer.pk).exists())

    def test_quick_timer_ignores_another_households_child(self):
        client = self.web(self.a.owner)
        response = client.post(
            reverse("core:timer-add-quick"), {"child": self.b.child.pk}
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            models.Timer.objects.filter(household=self.a.household, child=self.b.child)
        )

    def test_new_rows_land_in_the_active_household(self):
        client = self.web(self.a.owner)
        response = client.post(
            reverse("core:child-add"),
            {"first_name": "New", "last_name": "Baby", "birth_date": "2024-01-01"},
        )
        self.assertEqual(
            response.status_code,
            302,
            response.context and response.context["form"].errors,
        )
        child = models.Child.objects.get(first_name="New")
        self.assertEqual(child.household, self.a.household)
        response = client.post(
            reverse("core:tag-add"), {"name": "fresh", "color": "#112233"}
        )
        self.assertEqual(
            response.status_code,
            302,
            response.context and response.context["form"].errors,
        )
        self.assertEqual(
            models.Tag.objects.get(name="fresh").household, self.a.household
        )
        response = client.post(
            reverse("core:timer-add"),
            {"name": "mine", "start": timezone.now().isoformat()},
        )
        self.assertEqual(
            response.status_code,
            302,
            response.context and response.context["form"].errors,
        )
        self.assertEqual(
            models.Timer.objects.get(name="mine").household, self.a.household
        )

    def test_filters_offer_only_the_own_households_choices(self):
        client = self.web(self.a.owner)
        response = client.get(reverse("core:feeding-list"))
        form = response.context["filter"].form
        self.assertNotIn(self.b.child, list(form.fields["child"].queryset))
        self.assertNotIn(self.b.tag, list(form.fields["tag"].queryset))
        # A filter naming another household's child is invalid, so it is
        # ignored rather than applied.
        response = client.get(reverse("core:feeding-list"), {"child": self.b.child.pk})
        self.assertNotContains(response, "BetaKid")
        response = client.get(reverse("core:timer-list"))
        users = list(response.context["filter"].form.fields["user"].queryset)
        self.assertNotIn(self.b.owner, users)

    def test_tag_widget_suggests_only_the_own_households_tags(self):
        client = self.web(self.a.owner)
        response = client.get(reverse("core:note-add"))
        self.assertContains(response, "alpha-tag")
        self.assertNotContains(response, "beta-tag")

    def test_tags_are_per_household(self):
        client = self.web(self.a.owner)
        # The same tag name is allowed in both households.
        models.Tag.objects.create(household=self.a.household, name="shared")
        models.Tag.objects.create(household=self.b.household, name="shared")
        # Tagging an entry with a name only the other household has creates a
        # tag in this household instead of attaching theirs.
        entry = self.a.entries["note"]
        entry.tags.set(["beta-tag"])
        tag = entry.tags.get()
        self.assertEqual(tag.household, self.a.household)
        self.assertNotEqual(tag.pk, self.b.tag.pk)
        # Handing over a Tag object of another household is refused.
        from django.core.exceptions import PermissionDenied

        with self.assertRaises(PermissionDenied):
            entry.tags.add(self.b.tag)
        # The edit form creates a new tag in the own household as well.
        start = timezone.now() - datetime.timedelta(hours=1)
        response = client.post(
            reverse("core:note-add"),
            {
                "child": self.a.child.pk,
                "note": "hello",
                "time": start.isoformat(),
                "tags": "beta-tag",
            },
        )
        self.assertEqual(response.status_code, 302)
        note = models.Note.objects.get(note="hello")
        self.assertEqual(note.tags.get().household, self.a.household)
        self.assertEqual(models.Tag.objects.filter(name="beta-tag").count(), 2)

    def test_the_same_child_name_can_exist_in_two_households(self):
        a = models.Child.objects.create(
            household=self.a.household,
            first_name="Twin",
            birth_date=datetime.date(2022, 1, 1),
        )
        b = models.Child.objects.create(
            household=self.b.household,
            first_name="Twin",
            birth_date=datetime.date(2022, 1, 1),
        )
        self.assertEqual(a.slug, b.slug)
        client = self.web(self.a.owner)
        response = client.get(reverse("core:child", args=[a.slug]))
        self.assertEqual(response.context["object"], a)

    def test_child_counts_are_per_household(self):
        models.Child.refresh_count(self.a.household.pk)
        self.assertEqual(models.Child.count(self.a.household), 2)
        models.Child.objects.create(
            household=self.b.household,
            first_name="Third",
            birth_date=datetime.date(2022, 1, 1),
        )
        self.assertEqual(models.Child.count(self.a.household), 2)
        self.assertEqual(models.Child.count(self.b.household), 3)
        self.assertEqual(models.Child.count(None), 0)

    def test_a_household_with_one_child_goes_straight_to_it(self):
        self.a.second_child.delete()
        client = self.web(self.a.owner)
        response = client.get(reverse("dashboard:dashboard"))
        self.assertRedirects(
            response,
            reverse("dashboard:dashboard-child", args=[self.a.child.slug]),
            fetch_redirect_response=False,
        )

    def test_staff_pages_are_closed_to_members(self):
        client = self.web(self.a.owner)
        for url in ("/users/", "/users/add/", f"/users/{self.b.owner.pk}/edit/"):
            with self.subTest(url=url):
                self.assertIn(client.get(url).status_code, (302, 403))
        self.assertEqual(client.get("/admin/").status_code, 302)
        self.assertIn("login", client.get("/admin/").url)

    def test_the_api_browser_user_pages_do_not_list_other_households(self):
        client = self.web(self.a.owner)
        for url in ("/users/",):
            self.assertNotEqual(client.get(url).status_code, 200)

    def test_read_only_members_can_look_but_not_change(self):
        client = self.web(self.a.reader)
        self.assertEqual(client.get(reverse("core:note-list")).status_code, 200)
        self.assertEqual(
            client.get(
                reverse("core:note-update", args=[self.a.entries["note"].pk])
            ).status_code,
            403,
        )
        self.assertEqual(client.get(reverse("core:note-add")).status_code, 403)
        count = models.Note.objects.count()
        response = client.post(
            reverse("core:note-add"),
            {"child": self.a.child.pk, "note": "x", "time": timezone.now().isoformat()},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            client.post(
                reverse("core:note-delete", args=[self.a.entries["note"].pk])
            ).status_code,
            403,
        )
        self.assertEqual(models.Note.objects.count(), count)
        self.assertEqual(client.get(reverse("core:timeline")).status_code, 200)

    def test_a_user_without_a_household_gets_nothing(self):
        loner = get_user_model().objects.create_user("loner", password="pw")
        loner.is_superuser = True
        loner.save()
        client = self.web(loner)
        for url in (
            reverse("dashboard:dashboard"),
            reverse("core:timeline"),
            reverse("core:child-list"),
            reverse("core:child-add"),
            reverse("core:note-list"),
            reverse("core:tag-list"),
            reverse("core:child", args=[self.a.child.slug]),
            reverse("dashboard:dashboard-child", args=[self.a.child.slug]),
            reverse("reports:report-list", args=[self.a.child.slug]),
        ):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 403)

    def test_switching_household(self):
        carol = get_user_model().objects.create_user("carol", password="pw")
        carol.is_superuser = True
        carol.save()
        Membership.objects.create(
            user=carol, household=self.a.household, role=Membership.CAREGIVER
        )
        Membership.objects.create(
            user=carol, household=self.b.household, role=Membership.READ_ONLY
        )
        client = self.web(carol)
        url = reverse("core:child-list")
        # Without a choice, the household she joined first.
        self.assertContains(client.get(url), "AlphaKid")
        self.assertNotContains(client.get(url), "BetaKid")
        # She can switch to the other one she belongs to ...
        response = client.post(
            reverse("nesture:household-switch"), {"household": self.b.household.pk}
        )
        self.assertEqual(response.status_code, 302)
        self.assertContains(client.get(url), "BetaKid")
        self.assertNotContains(client.get(url), "AlphaKid")
        # ... and her role there applies: read-only in the second.
        self.assertEqual(client.get(reverse("core:note-add")).status_code, 403)
        # A household she is not a member of cannot be selected.
        stranger = Household.objects.create(name="Gamma household")
        response = client.post(
            reverse("nesture:household-switch"), {"household": stranger.pk}
        )
        self.assertEqual(response.status_code, 403)
        self.assertContains(client.get(url), "BetaKid")
        # A forged value in the session is ignored too.
        session = client.session
        session["household_id"] = stranger.pk
        session.save()
        self.assertContains(client.get(url), "AlphaKid")

    def test_household_settings_are_per_household(self):
        client = self.web(self.a.owner)
        response = client.post(
            reverse("nesture:household-settings"),
            {
                "name": "Alpha renamed",
                "nap_start_min": "01:00",
                "nap_start_max": "23:00",
                "feeding_diff_end": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.a.household.refresh_from_db()
        self.b.household.refresh_from_db()
        self.assertEqual(self.a.household.nap_start_min, datetime.time(1))
        self.assertTrue(self.a.household.feeding_diff_end)
        self.assertEqual(self.b.household.nap_start_min, datetime.time(6))
        self.assertFalse(self.b.household.feeding_diff_end)
        # Only the owner can change them, and only their own.
        reader = self.web(self.a.reader)
        self.assertEqual(
            reader.get(reverse("nesture:household-settings")).status_code, 403
        )

    def test_the_nap_default_uses_the_childs_household(self):
        self.b.household.nap_start_min = datetime.time(0)
        self.b.household.nap_start_max = datetime.time(23, 59)
        self.b.household.save()
        self.a.household.nap_start_min = datetime.time(0)
        self.a.household.nap_start_max = datetime.time(0)
        self.a.household.save()
        start = timezone.now()
        a = models.Sleep.objects.create(child=self.a.child, start=start, end=start)
        b = models.Sleep.objects.create(child=self.b.child, start=start, end=start)
        self.assertFalse(a.nap)
        self.assertTrue(b.nap)

    def test_uploaded_files_follow_the_household(self):
        import shutil
        import tempfile

        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        with override_settings(MEDIA_ROOT=folder):
            self.b.child.picture.save("kid.png", ContentFile(png()))
            self.a.child.picture.save("mine.png", ContentFile(png()))
            self.b.entries["note"].image.save("note.png", ContentFile(png()))
            mine = "/media/" + self.a.child.picture.name
            theirs = "/media/" + self.b.child.picture.name
            their_note = "/media/" + self.b.entries["note"].image.name
            client = self.web(self.a.owner)
            self.assertEqual(client.get(mine).status_code, 200)
            self.assertEqual(client.get(theirs).status_code, 404)
            self.assertEqual(client.get(their_note).status_code, 404)
            self.assertEqual(client.get("/media/nope.png").status_code, 404)
            self.assertEqual(client.get("/media/../manage.py").status_code, 404)
            # A resized copy belongs to whoever owns the original.
            stem = self.b.child.picture.name.rpartition(".")[0]
            self.assertEqual(
                client.get(f"/media/CACHE/images/{stem}/abc123.jpg").status_code, 404
            )
            # Without logging in there is nothing at all.
            self.assertEqual(HttpClient().get(mine).status_code, 404)
            # The other household's member can fetch it.
            self.assertEqual(self.web(self.b.owner).get(theirs).status_code, 200)

    # Support -------------------------------------------------------------

    @staticmethod
    def route_names():
        def walk(patterns, prefix=""):
            for pattern in patterns:
                if hasattr(pattern, "url_patterns"):
                    namespace = pattern.namespace
                    inner = f"{prefix}{namespace}:" if namespace else prefix
                    yield from walk(pattern.url_patterns, inner)
                elif pattern.name:
                    yield f"{prefix}{pattern.name}"

        return sorted(set(walk(get_resolver().url_patterns)))


class ApiIsolationTests(IsolationTestCase):
    def results(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        return response.data["results"]

    def test_lists_contain_only_the_own_household(self):
        client = self.api(self.a.owner)
        for prefix, model, basename in ENTRIES:
            with self.subTest(entry=basename):
                rows = self.results(client.get(reverse(f"api:{basename}-list")))
                ids = {row["id"] for row in rows}
                self.assertIn(self.a.entries[prefix].pk, ids)
                self.assertNotIn(self.b.entries[prefix].pk, ids)
        rows = self.results(client.get(reverse("api:child-list")))
        self.assertEqual(
            {r["slug"] for r in rows}, {self.a.child.slug, self.a.second_child.slug}
        )
        rows = self.results(client.get(reverse("api:tag-list")))
        self.assertEqual({r["slug"] for r in rows}, {self.a.tag.slug})
        rows = self.results(client.get(reverse("api:timer-list")))
        self.assertEqual({r["id"] for r in rows}, {self.a.timer.pk})
        rows = self.results(client.get(reverse("api:appdata-list")))
        self.assertEqual({r["id"] for r in rows}, {self.a.appdata.pk})
        rows = self.results(client.get(reverse("api:webhookendpoint-list")))
        self.assertEqual({r["id"] for r in rows}, {self.a.endpoint.pk})

    def test_other_households_objects_are_not_found(self):
        client = self.api(self.a.owner)
        b = self.b
        targets = [
            (
                reverse(f"api:{basename}-detail", args=[b.entries[prefix].pk]),
                model,
                b.entries[prefix].pk,
            )
            for prefix, model, basename in ENTRIES
        ]
        targets += [
            (reverse("api:timer-detail", args=[b.timer.pk]), models.Timer, b.timer.pk),
            (
                reverse("api:appdata-detail", args=[b.appdata.pk]),
                models.AppData,
                b.appdata.pk,
            ),
            (
                reverse("api:webhookendpoint-detail", args=[b.endpoint.pk]),
                WebhookEndpoint,
                b.endpoint.pk,
            ),
            (
                reverse("api:child-detail", args=[b.child.slug]),
                models.Child,
                b.child.pk,
            ),
            (reverse("api:tag-detail", args=[b.tag.slug]), models.Tag, b.tag.pk),
        ]
        for url, model, pk in targets:
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 404)
                self.assertEqual(client.patch(url, {}, format="json").status_code, 404)
                self.assertEqual(client.delete(url).status_code, 404)
                self.assertTrue(model.objects.filter(pk=pk).exists())
        self.assertEqual(
            client.patch(reverse("api:timer-restart", args=[b.timer.pk])).status_code,
            404,
        )

    def test_entries_cannot_reference_another_households_child(self):
        client = self.api(self.a.owner)
        now = timezone.now()
        payloads = {
            "bmi": {"bmi": 1, "date": str(timezone.localdate())},
            "diaperchange": {"time": now.isoformat(), "wet": True, "solid": False},
            "feeding": {
                "start": (now - datetime.timedelta(hours=1)).isoformat(),
                "end": now.isoformat(),
                "type": "formula",
                "method": "bottle",
            },
            "head-circumference": {
                "head_circumference": 1,
                "date": str(timezone.localdate()),
            },
            "height": {"height": 1, "date": str(timezone.localdate())},
            "medication": {"name": "x", "time": now.isoformat()},
            "note": {"note": "x", "time": now.isoformat()},
            "pumping": {
                "start": (now - datetime.timedelta(hours=1)).isoformat(),
                "end": now.isoformat(),
                "amount": 1,
            },
            "sleep": {
                "start": (now - datetime.timedelta(hours=1)).isoformat(),
                "end": now.isoformat(),
            },
            "temperature": {"temperature": 37, "time": now.isoformat()},
            "tummytime": {
                "start": (now - datetime.timedelta(hours=1)).isoformat(),
                "end": now.isoformat(),
            },
            "weight": {"weight": 1, "date": str(timezone.localdate())},
        }
        for prefix, model, basename in ENTRIES:
            with self.subTest(entry=basename):
                before = model.objects.count()
                url = reverse(f"api:{basename}-list")
                response = client.post(
                    url, {**payloads[prefix], "child": self.b.child.pk}, format="json"
                )
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("child", response.data)
                self.assertEqual(model.objects.count(), before)
                # The own child works, so the failure was the child.
                response = client.post(
                    url, {**payloads[prefix], "child": self.a.child.pk}, format="json"
                )
                self.assertEqual(response.status_code, 201, response.content)
                # An update cannot move an entry to the other household.
                url = reverse(f"api:{basename}-detail", args=[response.data["id"]])
                response = client.patch(url, {"child": self.b.child.pk}, format="json")
                self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(
            client.post(
                reverse("api:appdata-list"),
                {"child": self.b.child.pk, "app": "x", "key": "y", "value": 1},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                reverse("api:timer-list"),
                {"child": self.b.child.pk, "name": "x"},
                format="json",
            ).status_code,
            400,
        )

    def test_timers_cannot_be_given_to_outsiders_or_consumed_across_households(self):
        client = self.api(self.a.owner)
        response = client.post(
            reverse("api:timer-list"),
            {"name": "x", "user": self.b.owner.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("user", response.data)
        now = timezone.now()
        response = client.post(
            reverse("api:sleep-list"),
            {"child": self.a.child.pk, "timer": self.b.timer.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("timer", response.data)
        self.assertTrue(models.Timer.objects.filter(pk=self.b.timer.pk).exists())

    def test_created_rows_belong_to_the_active_household(self):
        client = self.api(self.a.owner)
        response = client.post(
            reverse("api:child-list"),
            {"first_name": "Apicreated", "birth_date": "2024-02-02"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            models.Child.objects.get(first_name="Apicreated").household,
            self.a.household,
        )
        response = client.post(
            reverse("api:tag-list"),
            {"name": "apitag", "color": "#aabbcc"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            models.Tag.objects.get(name="apitag").household, self.a.household
        )
        # A tag name the other household already uses is free here ...
        response = client.post(
            reverse("api:tag-list"),
            {"name": "beta-tag", "color": "#aabbcc"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        # ... but not twice within the household.
        response = client.post(
            reverse("api:tag-list"),
            {"name": "beta-tag", "color": "#aabbcc"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        response = client.post(
            reverse("api:timer-list"), {"name": "apitimer"}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            models.Timer.objects.get(name="apitimer").household, self.a.household
        )
        response = client.post(
            reverse("api:webhookendpoint-list"),
            {"name": "mine", "url": "https://example.com/x", "secret": "s" * 20},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            WebhookEndpoint.objects.get(name="mine").household, self.a.household
        )

    def test_tags_on_entries_stay_in_the_household(self):
        client = self.api(self.a.owner)
        now = timezone.now()
        response = client.post(
            reverse("api:note-list"),
            {
                "child": self.a.child.pk,
                "note": "tagged",
                "time": now.isoformat(),
                "tags": ["beta-tag", "alpha-tag"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        note = models.Note.objects.get(note="tagged")
        tags = list(note.tags.all())
        self.assertEqual({t.household_id for t in tags}, {self.a.household.pk})
        self.assertNotIn(self.b.tag.pk, [t.pk for t in tags])
        self.assertEqual(
            models.Tag.objects.filter(household=self.b.household).count(), 1
        )

    def test_the_household_header(self):
        carol = get_user_model().objects.create_user("carol", password="pw")
        carol.is_superuser = True
        carol.save()
        Membership.objects.create(
            user=carol, household=self.a.household, role=Membership.OWNER
        )
        Membership.objects.create(
            user=carol, household=self.b.household, role=Membership.READ_ONLY
        )
        # Default: the first household she joined.
        rows = self.results(self.api(carol).get(reverse("api:child-list")))
        self.assertEqual(
            {r["slug"] for r in rows}, {self.a.child.slug, self.a.second_child.slug}
        )
        # The header picks the other one, and her role there applies.
        client = self.api(carol, self.b.household)
        rows = self.results(client.get(reverse("api:child-list")))
        self.assertEqual(
            {r["slug"] for r in rows}, {self.b.child.slug, self.b.second_child.slug}
        )
        response = client.post(
            reverse("api:note-list"),
            {"child": self.b.child.pk, "note": "x", "time": timezone.now().isoformat()},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        # A household she is not in is refused, not replaced by a default.
        stranger = Household.objects.create(name="Gamma household")
        for value in (str(stranger.pk), "abc", "999999"):
            client = APIClient()
            client.force_authenticate(carol)
            client.credentials(HTTP_X_HOUSEHOLD=value)
            self.assertEqual(client.get(reverse("api:child-list")).status_code, 403)
        # A user of one household cannot name the other.
        client = self.api(self.a.owner, self.b.household)
        self.assertEqual(client.get(reverse("api:child-list")).status_code, 403)

    def test_read_only_members_can_read_but_not_write(self):
        client = self.api(self.a.reader)
        self.assertEqual(client.get(reverse("api:note-list")).status_code, 200)
        self.assertEqual(
            client.post(
                reverse("api:note-list"),
                {
                    "child": self.a.child.pk,
                    "note": "x",
                    "time": timezone.now().isoformat(),
                },
                format="json",
            ).status_code,
            403,
        )
        url = reverse("api:note-detail", args=[self.a.entries["note"].pk])
        self.assertEqual(
            client.patch(url, {"note": "y"}, format="json").status_code, 403
        )
        self.assertEqual(client.delete(url).status_code, 403)

    def test_a_user_without_a_household_gets_nothing(self):
        loner = get_user_model().objects.create_user("loner", password="pw")
        loner.is_superuser = True
        loner.save()
        client = self.api(loner)
        for prefix, model, basename in ENTRIES:
            with self.subTest(entry=basename):
                self.assertEqual(
                    client.get(reverse(f"api:{basename}-list")).status_code, 403
                )
        for name in (
            "child",
            "tag",
            "timer",
            "appdata",
            "webhookendpoint",
            "caregiver",
        ):
            with self.subTest(entry=name):
                self.assertEqual(
                    client.get(reverse(f"api:{name}-list")).status_code, 403
                )

    def test_caregiver_accounts_are_per_household_and_owner_only(self):
        from django.conf import settings
        from django.contrib.auth.models import Group

        group = Group.objects.get(name=settings.NESTURE["CAREGIVER_GROUP_NAME"])
        sitter = get_user_model().objects.create_user("sitter-b", password="pw")
        sitter.groups.add(group)
        Membership.objects.create(
            user=sitter, household=self.b.household, role=Membership.CAREGIVER
        )
        client = self.api(self.a.owner)
        rows = self.results(client.get(reverse("api:caregiver-list")))
        self.assertNotIn("sitter-b", [r["username"] for r in rows])
        self.assertEqual(
            client.get(reverse("api:caregiver-detail", args=[sitter.pk])).status_code,
            404,
        )
        self.assertEqual(
            client.patch(
                reverse("api:caregiver-detail", args=[sitter.pk]),
                {"is_active": False},
                format="json",
            ).status_code,
            404,
        )
        sitter.refresh_from_db()
        self.assertTrue(sitter.is_active)
        # A new caregiver joins the household of the owner who created them.
        response = client.post(
            reverse("api:caregiver-list"), {"username": "sitter-a"}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.content)
        created = get_user_model().objects.get(username="sitter-a")
        self.assertEqual(
            list(created.memberships.values_list("household", "role")),
            [(self.a.household.pk, Membership.CAREGIVER)],
        )
        # Only an owner can manage caregivers.
        reader = self.api(self.a.reader)
        self.assertEqual(reader.get(reverse("api:caregiver-list")).status_code, 403)

    def test_the_profile_is_the_users_own(self):
        response = self.api(self.a.owner).get(reverse("api:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["username"], "alpha-owner")


class WebhookIsolationTests(IsolationTestCase):
    def test_changes_are_announced_only_to_the_households_endpoints(self):
        WebhookEvent.objects.all().delete()
        now = timezone.now()
        models.Note.objects.create(child=self.a.child, note="news", time=now)
        events = WebhookEvent.objects.all()
        self.assertEqual({e.endpoint_id for e in events}, {self.a.endpoint.pk})
        self.assertEqual({e.type for e in events}, {"note.created"})
        WebhookEvent.objects.all().delete()
        models.Note.objects.create(child=self.b.child, note="news", time=now)
        self.assertEqual(
            {e.endpoint_id for e in WebhookEvent.objects.all()}, {self.b.endpoint.pk}
        )

    def test_deleting_a_child_does_not_announce_to_other_households(self):
        WebhookEvent.objects.all().delete()
        self.a.second_child.delete()
        self.assertFalse(WebhookEvent.objects.filter(endpoint=self.b.endpoint).exists())


class RouteCoverageTests(IsolationTestCase):
    """Every route is either covered by a test in this module or exempt."""

    # Route names (without the namespace) the tests above go through, by
    # prefix and by exact name.
    COVERED_PREFIXES = (
        "core:",
        "reports:",
        "dashboard:",
        "api:",
    )

    def test_every_route_is_covered(self):
        covered = set()
        for prefix, _, basename in ENTRIES:
            for suffix in ("list", "add", "update", "delete"):
                covered.add(f"core:{prefix}-{suffix}")
            covered.add(f"api:{basename}-list")
            covered.add(f"api:{basename}-detail")
        for name in (
            "child-list",
            "child-add",
            "child",
            "child-update",
            "child-delete",
            "tag-list",
            "tag-add",
            "tag-detail",
            "tag-update",
            "tag-delete",
            "timer-list",
            "timer-add",
            "timer-add-quick",
            "timer-detail",
            "timer-update",
            "timer-delete",
            "timer-restart",
            "timeline",
            "bottle-feeding-add",
        ):
            covered.add(f"core:{name}")
        covered |= {"dashboard:dashboard", "dashboard:dashboard-child"}
        covered |= {
            n for n in WebIsolationTests.route_names() if n.startswith("reports:")
        }
        for basename in (
            "child",
            "tag",
            "timer",
            "appdata",
            "webhookendpoint",
            "caregiver",
        ):
            covered.add(f"api:{basename}-list")
            covered.add(f"api:{basename}-detail")
        covered |= {"api:timer-restart"}
        # Entry names that differ from the URL prefix used above.
        covered |= {
            "core:tummytime-list",
            "core:tummytime-add",
            "core:head-circumference-list",
            "core:head-circumference-add",
        }
        missing = []
        for name in WebIsolationTests.route_names():
            if name in covered or name in EXEMPT_ROUTES:
                continue
            if name.startswith("rest_framework:") or name.startswith("admin:"):
                continue
            if name.startswith("set_language") or name == "set_language":
                continue
            missing.append(name)
        self.assertEqual(
            missing,
            [],
            "These routes are not covered by the cross-household tests. Test "
            "them in nesture/tests/tests_tenant_isolation.py or add them to "
            "EXEMPT_ROUTES with the reason they hold no household data.",
        )
