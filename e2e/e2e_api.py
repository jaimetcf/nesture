# -*- coding: utf-8 -*-
"""The REST API, as a client with a token uses it, and the browsable API."""

from core import models
from e2e.base import E2ETestCase, expect
from nesture.models import ApiToken, Membership
from webhooks.models import WebhookEndpoint


class ApiTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.household = self.household_of(self.owner)
        self.child = self.make_child(self.household)
        _, self.key = ApiToken.issue(self.owner, "tests")
        self.client = self.api(self.key)

    def tearDown(self):
        self.client.dispose()
        super().tearDown()

    def api(self, key, **headers):
        return self.playwright.request.new_context(
            base_url=self.live_server_url,
            extra_http_headers={"Authorization": f"Token {key}", **headers},
        )

    def test_the_api_needs_a_token(self):
        anonymous = self.playwright.request.new_context(base_url=self.live_server_url)
        self.assertIn(anonymous.get("/api/children/").status, (401, 403))
        anonymous.dispose()

    def test_children_create_read_update_delete(self):
        response = self.client.post(
            "/api/children/",
            data={
                "first_name": "Cal",
                "last_name": "Smith",
                "birth_date": "2025-01-01",
            },
        )
        self.assertEqual(response.status, 201, response.text())
        child = models.Child.objects.get(first_name="Cal")
        self.assertEqual(child.household, self.household)
        url = f"/api/children/{child.slug}/"
        self.assertEqual(self.client.get(url).json()["first_name"], "Cal")
        self.assertEqual(
            self.client.patch(url, data={"first_name": "Cass"}).status, 200
        )
        url = f"/api/children/{models.Child.objects.get(pk=child.pk).slug}/"
        child.refresh_from_db()
        self.assertEqual(child.first_name, "Cass")
        self.assertEqual(self.client.delete(url).status, 204)
        self.assertFalse(models.Child.objects.filter(pk=child.pk).exists())

    def test_entries_over_the_api_show_up_in_the_pages(self):
        response = self.client.post(
            "/api/notes/",
            data={
                "child": self.child.pk,
                "note": "From the API",
                "time": "2025-06-01T10:00:00Z",
            },
        )
        self.assertEqual(response.status, 201, response.text())
        self.log_in(self.owner)
        self.page.goto("/notes/")
        expect(self.page.get_by_text("From the API")).to_be_visible()

    def test_an_entry_for_another_households_child_is_refused(self):
        other = self.make_user("other@example.com")
        stranger_child = self.make_child(self.household_of(other), "Ben", "Beta")
        response = self.client.post(
            "/api/notes/",
            data={
                "child": stranger_child.pk,
                "note": "intruder",
                "time": "2025-06-01T10:00:00Z",
            },
        )
        self.assertEqual(response.status, 400)
        self.assertFalse(models.Note.objects.filter(note="intruder").exists())

    def test_choose_the_household_with_a_header(self):
        other_owner = self.make_user("other@example.com")
        other = self.household_of(other_owner)
        Membership.objects.create(
            user=other_owner, household=self.household, role="read_only"
        )
        key = ApiToken.issue(other_owner, "t")[1]
        self.make_child(other, "Ben", "Beta")
        client = self.api(key, **{"X-Household": str(self.household.pk)})
        names = [
            c["first_name"] for c in client.get("/api/children/").json()["results"]
        ]
        self.assertEqual(names, ["Bea"])
        # Read-only there: it can look but not write.
        response = client.post(
            "/api/notes/",
            data={"child": self.child.pk, "note": "x", "time": "2025-06-01T10:00:00Z"},
        )
        self.assertEqual(response.status, 403)
        client.dispose()

    def test_read_only_and_caregiver_tokens_follow_their_roles(self):
        for role, can_add_child in (("caregiver", False), ("read_only", False)):
            user = self.make_user(f"{role}@example.com", role, self.household)
            client = self.api(ApiToken.issue(user, "t")[1])
            self.assertEqual(client.get("/api/children/").status, 200)
            response = client.post(
                "/api/children/", data={"first_name": "X", "birth_date": "2025-01-01"}
            )
            self.assertEqual(response.status, 403, role)
            client.dispose()

    def test_only_owners_see_caregivers_and_webhooks(self):
        self.assertEqual(self.client.get("/api/caregivers/").status, 200)
        self.assertEqual(
            self.client.post(
                "/api/webhook-endpoints/",
                data={
                    "name": "Home",
                    "url": "https://example.com/hook",
                    "secret": "s3cret-value-123",
                    "events": ["note.created"],
                },
            ).status
            in (200, 201),
            True,
        )
        self.assertEqual(WebhookEndpoint.objects.get().household, self.household)
        member = self.make_user("sam@example.com", "caregiver", self.household)
        client = self.api(ApiToken.issue(member, "t")[1])
        self.assertEqual(client.get("/api/caregivers/").status, 403)
        self.assertEqual(client.get("/api/webhook-endpoints/").status, 403)
        client.dispose()

    def test_the_profile_and_schema_endpoints(self):
        profile = self.client.get("/api/profile").json()
        self.assertEqual(profile["user"]["username"], "owner@example.com")
        self.assertTrue(profile["api_key"])
        self.assertEqual(self.client.get("/api/schema").status, 200)

    def test_the_browsable_api_opens_for_a_logged_in_user(self):
        self.log_in(self.owner)
        response = self.page.goto("/api/")
        self.assertEqual(response.status, 200)
        self.assertIn("children", self.page.content())
        self.page.goto("/api/children/")
        expect(self.page.locator("body")).to_contain_text("Bea")
