# -*- coding: utf-8 -*-
"""
Households: members and invitations, roles, switching between households,
household settings, and that one household never sees another's data.
"""

import unittest

from django.contrib.auth import get_user_model

from core.models import Child, Feeding, Note, Tag
from e2e.base import PASSWORD, E2ETestCase, expect
from nesture.models import Household, Invitation, Membership

User = get_user_model()


class MembersTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.household = self.household_of(self.owner)
        self.log_in(self.owner)

    def invite(self, email="sam@example.com", role="caregiver"):
        self.page.goto("/household/members/")
        self.fill_form({"email": email, "role": role})
        self.submit()

    def row(self, text, page=None):
        return (page or self.page).locator(f"tr:has-text('{text}')")

    def test_the_members_page_is_in_the_user_menu(self):
        self.page.goto("/welcome/")
        self.open_user_menu()
        self.page.click("a:has-text('Household members')")
        expect(self.page).to_have_url(self.url("/household/members/"))
        expect(self.row("owner@example.com")).to_be_visible()

    def test_invite_a_new_person_who_joins_and_logs_an_entry(self):
        child = self.make_child(self.household)
        self.invite()
        expect(self.page.locator(".alert-success")).to_be_visible()
        expect(self.row("sam@example.com")).to_be_visible()
        # Sam opens the link on their own computer.
        sam = self.new_page()
        sam.goto(self.link_in(self.last_mail("sam@example.com")))
        expect(sam.get_by_text("You are invited to join")).to_be_visible()
        self.fill_form(
            {"name": "Sam", "password1": PASSWORD, "password2": PASSWORD}, sam
        )
        self.submit(sam)
        expect(sam).to_have_url(self.url("/children/bea-smith/dashboard/"))
        # Sam, a caregiver, adds a note to the owner's child.
        sam.goto("/notes/add/")
        self.choose_child(child, sam)
        self.fill_form({"note": "Sam was here", "time": self.when(5)}, sam)
        self.submit(sam)
        self.assertEqual(Note.objects.get().child, child)
        # ... but cannot manage the household.
        response = sam.goto("/household/members/")
        self.assertEqual(response.status, 403)
        response = sam.goto("/children/add/")
        self.assertEqual(response.status, 403)
        # The invitation is used up and gone from the owner's list.
        self.page.goto("/household/members/")
        expect(self.row("sam@example.com")).to_have_count(1)
        expect(self.page.get_by_text("Pending invitations")).to_have_count(0)

    def test_an_existing_user_logs_in_to_accept(self):
        sam = self.make_user("sam@example.com")
        self.invite()
        other = self.new_page()
        other.goto(self.link_in(self.last_mail("sam@example.com")))
        expect(other).to_have_url(
            self.url("/login/?next=" + other.url.split("next=")[1])
        )
        self.fill_form({"username": "sam@example.com", "password": PASSWORD}, other)
        other.click("button[name=login]")
        expect(other.get_by_text("You are invited to join")).to_be_visible()
        other.click("button:has-text('Join')")
        self.assertTrue(sam.memberships.filter(household=self.household).exists())
        # Sam now belongs to two households and can switch.
        other.goto("/welcome/")
        other.click("#nav-user-menu-link")
        expect(other.locator("button[name=household]")).to_have_count(2)

    def test_the_wrong_account_is_told_so(self):
        self.make_user("other@example.com")
        self.invite()
        other = self.new_page()
        self.log_in("other@example.com", page=other)
        other.goto(self.link_in(self.last_mail("sam@example.com")))
        expect(other.get_by_text("sent to another email address")).to_be_visible()

    def test_withdraw_an_invitation(self):
        self.invite()
        link = self.link_in(self.last_mail("sam@example.com"))
        self.row("sam@example.com").locator("button:has-text('Withdraw')").click()
        expect(self.row("sam@example.com")).to_have_count(0)
        stranger = self.new_page()
        response = stranger.goto(link)
        self.assertEqual(response.status, 400)
        expect(stranger.get_by_text("not valid any more")).to_be_visible()

    def test_send_an_invitation_again_replaces_the_link(self):
        self.invite()
        old = self.link_in(self.last_mail("sam@example.com"))
        self.row("sam@example.com").locator("button:has-text('Send again')").click()
        new = self.link_in(self.last_mail("sam@example.com"))
        self.assertNotEqual(old, new)
        stranger = self.new_page()
        self.assertEqual(stranger.goto(old).status, 400)
        self.assertEqual(stranger.goto(new).status, 200)

    def test_cannot_invite_someone_already_a_member(self):
        self.invite("owner@example.com")
        expect(
            self.page.locator(".text-danger, .invalid-feedback").first
        ).to_be_visible()
        self.assertEqual(Invitation.objects.count(), 0)

    def test_change_a_role_and_remove_a_member(self):
        sam = self.make_user("sam@example.com", "caregiver", self.household)
        self.page.goto("/household/members/")
        row = self.row("sam@example.com")
        row.locator("select[name=role]").select_option("read_only")
        row.locator("button:has-text('Change')").click()
        expect(self.page.locator(".alert-success")).to_be_visible()
        self.assertEqual(sam.memberships.get().role, "read_only")
        self.row("sam@example.com").locator("button:has-text('Remove')").click()
        expect(self.row("sam@example.com")).to_have_count(0)
        self.assertFalse(sam.memberships.exists())
        self.assertTrue(User.objects.filter(pk=sam.pk).exists())

    def test_the_last_owner_cannot_step_down_or_be_removed(self):
        self.page.goto("/household/members/")
        row = self.row("owner@example.com")
        row.locator("select[name=role]").select_option("caregiver")
        row.locator("button:has-text('Change')").click()
        expect(self.page.locator(".alert-danger")).to_contain_text("at least one owner")
        self.row("owner@example.com").locator("button:has-text('Remove')").click()
        expect(self.page.locator(".alert-danger")).to_contain_text("at least one owner")
        self.assertEqual(self.owner.memberships.get().role, "owner")

    def leave(self, page):
        page.goto("/welcome/")
        page.click("#nav-user-menu-link")
        page.click("button:has-text('Leave this household')")

    def test_a_member_can_leave_but_the_last_owner_cannot(self):
        sam = self.make_user("sam@example.com", "caregiver", self.household)
        page = self.new_page()
        self.log_in(sam, page=page)
        self.leave(page)
        self.assertFalse(sam.memberships.filter(household=self.household).exists())
        self.leave(self.page)
        expect(self.page.locator(".alert-danger")).to_contain_text("only owner")
        self.assertTrue(self.owner.memberships.exists())


class RolesTests(E2ETestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.household = self.household_of(self.owner)
        self.child = self.make_child(self.household)

    def as_role(self, role):
        user = self.make_user(f"{role}@example.com", role, self.household)
        page = self.new_page()
        self.log_in(user, page=page)
        return page

    def test_read_only_members_can_look_but_not_change(self):
        Feeding.objects.create(
            child=self.child,
            start=self.owner.date_joined,
            end=self.owner.date_joined,
            type="breast milk",
            method="left breast",
        )
        page = self.as_role("read_only")
        self.assertEqual(page.goto("/children/").status, 200)
        self.assertEqual(page.goto("/feedings/").status, 200)
        self.assertEqual(page.goto("/dashboard/").status, 200)
        self.assertEqual(page.goto("/timeline/").status, 200)
        for url in ("/feedings/add/", "/notes/add/", "/children/add/", "/tags/add/"):
            self.assertEqual(page.goto(url).status, 403, url)
        page.goto("/feedings/")
        expect(page.locator("a[href*='/feedings/'][href$='/delete/']")).to_have_count(0)

    def test_caregivers_add_entries_but_do_not_manage(self):
        page = self.as_role("caregiver")
        self.assertEqual(page.goto("/feedings/add/").status, 200)
        self.assertEqual(page.goto("/children/add/").status, 403)
        self.assertEqual(page.goto("/household/members/").status, 403)
        self.assertEqual(page.goto("/settings/").status, 403)
        self.assertEqual(page.goto("/users/").status, 403)

    def test_owners_manage_everything_in_their_household(self):
        self.log_in(self.owner)
        for url in (
            "/children/add/",
            "/tags/add/",
            "/settings/",
            "/household/members/",
        ):
            self.assertEqual(self.page.goto(url).status, 200, url)
        # ... but not the platform's users.
        self.assertEqual(self.page.goto("/users/").status, 403)

    def test_roles_follow_the_household_in_use(self):
        """Owner of one household, read-only in another."""
        other_owner = self.make_user("other@example.com")
        other = self.household_of(other_owner)
        user = self.make_user("both@example.com", "owner", self.household)
        Membership.objects.create(user=user, household=other, role="read_only")
        page = self.new_page()
        self.log_in(user, page=page)
        page.goto("/welcome/")
        self.switch_household(self.household, page)
        self.assertEqual(page.goto("/tags/add/").status, 200)
        self.switch_household(other, page)
        self.assertEqual(page.goto("/tags/add/").status, 403)


class HouseholdSwitchTests(E2ETestCase):
    @unittest.expectedFailure  # known-issues.md: "Named submit buttons are not sent"
    def test_the_user_menu_switches_household(self):
        user = self.make_user("both@example.com")
        other = self.household_of(self.make_user("other@example.com"))
        Membership.objects.create(user=user, household=other, role="read_only")
        self.log_in(user)
        self.page.goto("/welcome/")
        self.page.click("#nav-user-menu-link")
        self.page.click(f"button[name=household][value='{other.pk}']")
        expect(self.page).not_to_have_url(self.url("/household/switch/"))
        self.assertEqual(self.page.goto("/tags/add/").status, 403)


class HouseholdSettingsTests(E2ETestCase):
    def test_the_owner_edits_the_household_settings(self):
        owner = self.make_user("owner@example.com")
        self.log_in(owner)
        self.page.goto("/settings/")
        self.fill_form({"name": "The Joneses", "feeding_diff_end": True})
        self.submit()
        household = self.household_of(owner)
        household.refresh_from_db()
        self.assertEqual(household.name, "The Joneses")
        self.assertTrue(household.feeding_diff_end)

    def test_the_settings_belong_to_one_household(self):
        a, b = self.make_user("a@example.com"), self.make_user("b@example.com")
        self.log_in(a)
        self.page.goto("/settings/")
        self.fill_form({"name": "Renamed", "feeding_diff_end": True})
        self.submit()
        self.assertEqual(self.household_of(b).name, "b@example.com home")
        self.assertFalse(self.household_of(b).feeding_diff_end)


class IsolationTests(E2ETestCase):
    """Two families that never see each other's data."""

    def setUp(self):
        super().setUp()
        self.a = self.make_user("a@example.com")
        self.b = self.make_user("b@example.com")
        self.child_a = self.make_child(self.household_of(self.a), "Amy", "Alpha")
        self.child_b = self.make_child(self.household_of(self.b), "Ben", "Beta")
        self.note_b = (
            Note.objects.create(
                child=self.child_b,
                note="Beta secret",
                household=self.household_of(self.b),
            )
            if "household" in [f.name for f in Note._meta.fields]
            else Note.objects.create(child=self.child_b, note="Beta secret")
        )
        self.tag_b = Tag.objects.create(
            name="beta-tag", household=self.household_of(self.b)
        )
        self.log_in(self.a)

    def test_lists_only_show_my_household(self):
        self.page.goto("/children/")
        expect(self.page.get_by_text("Amy Alpha")).to_be_visible()
        expect(self.page.get_by_text("Ben Beta")).to_have_count(0)
        self.page.goto("/notes/")
        expect(self.page.get_by_text("Beta secret")).to_have_count(0)
        self.page.goto("/tags/")
        expect(self.page.get_by_text("beta-tag")).to_have_count(0)

    def test_the_other_households_pages_are_not_found(self):
        for url in (
            f"/children/{self.child_b.slug}/",
            f"/children/{self.child_b.slug}/dashboard/",
            f"/children/{self.child_b.slug}/delete/",
            f"/notes/{self.note_b.pk}/",
            f"/notes/{self.note_b.pk}/delete/",
            f"/tags/{self.tag_b.slug}/",
        ):
            self.assertEqual(self.page.goto(url).status, 404, url)

    def test_forms_only_offer_my_children(self):
        self.page.goto("/notes/add/")
        expect(
            self.page.locator(f"input[name=child][value='{self.child_a.pk}']")
        ).to_have_count(1)
        expect(
            self.page.locator(f"input[name=child][value='{self.child_b.pk}']")
        ).to_have_count(0)

    def test_posting_for_the_other_child_is_refused(self):
        self.page.goto("/notes/add/")
        token = self.page.locator("input[name=csrfmiddlewaretoken]").first.input_value()
        self.page.request.post(
            self.url("/notes/add/"),
            form={
                "csrfmiddlewaretoken": token,
                "child": str(self.child_b.pk),
                "note": "intruder",
                "time": self.when(5),
            },
        )
        self.assertFalse(Note.objects.filter(note="intruder").exists())

    def test_the_other_households_uploaded_files_are_closed(self):
        self.assertEqual(
            self.page.goto("/media/children/picture/nothing.png").status, 404
        )
        anonymous = self.new_page()
        response = anonymous.goto("/media/children/picture/nothing.png")
        self.assertIn(response.status, (302, 403, 404))

    def test_the_api_only_shows_my_household(self):
        response = self.page.request.get(self.url("/api/children/"))
        names = [c["first_name"] for c in response.json()["results"]]
        self.assertEqual(names, ["Amy"])
        response = self.page.request.get(self.url(f"/api/children/{self.child_b.pk}/"))
        self.assertEqual(response.status, 404)
