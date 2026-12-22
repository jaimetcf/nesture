# -*- coding: utf-8 -*-
"""
Accounts: signing up, invitations and members, email change, deletion, API
tokens, two-factor login, rate limits, and the hosted-product guards.
"""

import re
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.core.cache import cache
from django.core.checks import run_checks
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from core import models as core_models
from nesture import net, permissions, totp
from nesture.models import (
    ApiToken,
    Household,
    Invitation,
    Membership,
    RecoveryCode,
    TotpDevice,
)

User = get_user_model()
GOOD_PASSWORD = "a-long-unusual-password-4821"


def link_in(message):
    """The one link in an email."""
    return re.search(r"https?://\S+", message.body).group(0)


def path_of(link):
    return re.sub(r"^https?://[^/]+", "", link)


class AccountTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def make_user(self, email, role=Membership.OWNER, household=None, **extra):
        user = User.objects.create_user(
            username=email, email=email, password=GOOD_PASSWORD, **extra
        )
        household = household or Household.objects.create(name=f"{email} home")
        Membership.objects.create(user=user, household=household, role=role)
        return user

    def login(self, user, client=None):
        client = client or self.client
        client.login(username=user.username, password=GOOD_PASSWORD)
        return client


class SignUpTests(AccountTestCase):
    def sign_up(self, email="mia@example.com", **extra):
        data = {"name": "Mia", "email": email, "household_name": "The Smiths"}
        data.update(extra)
        return self.client.post(reverse("nesture:signup"), data)

    def test_sign_up_page_is_linked_from_login(self):
        response = self.client.get(reverse("nesture:login"))
        self.assertContains(response, reverse("nesture:signup"))

    @override_settings(SIGNUP_ENABLED=False)
    def test_sign_up_can_be_switched_off(self):
        self.assertEqual(self.client.get(reverse("nesture:signup")).status_code, 404)
        self.assertEqual(self.sign_up().status_code, 404)
        self.assertNotContains(
            self.client.get(reverse("nesture:login")), reverse("nesture:signup")
        )

    def test_asking_to_sign_up_creates_nothing_but_sends_a_link(self):
        response = self.sign_up()
        self.assertRedirects(response, reverse("nesture:signup-sent"))
        # No account exists until the address is proved, so nobody can claim
        # an address (and its password) before its owner.
        self.assertFalse(User.objects.filter(email="mia@example.com").exists())
        self.assertFalse(Household.objects.filter(name="The Smiths").exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["mia@example.com"])
        self.assertIn("/signup/verify/", link_in(mail.outbox[0]))

    def test_the_link_creates_the_account_household_and_owner(self):
        self.sign_up()
        link = path_of(link_in(mail.outbox[0]))
        self.assertEqual(self.client.get(link).status_code, 200)
        response = self.client.post(
            link, {"password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD}
        )
        self.assertRedirects(
            response, reverse("nesture:root-router"), fetch_redirect_response=False
        )
        user = User.objects.get(email="mia@example.com")
        self.assertEqual(user.username, "mia@example.com")
        self.assertEqual(user.first_name, "Mia")
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        membership = user.memberships.get()
        self.assertEqual(membership.role, Membership.OWNER)
        self.assertEqual(membership.household.name, "The Smiths")
        # Logged in, and acting in the new household.
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.assertEqual(self.client.session["household_id"], membership.household_id)

    def test_a_new_family_can_log_an_entry_unaided(self):
        self.sign_up()
        link = path_of(link_in(mail.outbox[0]))
        self.client.post(link, {"password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD})
        response = self.client.post(
            reverse("core:child-add"),
            {"first_name": "Bea", "last_name": "Smith", "birth_date": "2024-01-01"},
        )
        self.assertEqual(response.status_code, 302)
        child = core_models.Child.objects.get(first_name="Bea")
        self.assertEqual(child.household.name, "The Smiths")
        response = self.client.post(
            reverse("core:note-add"),
            {
                "child": child.pk,
                "note": "First note",
                "time": timezone.localtime().strftime("%Y-%m-%d %H:%M:%S"),
            },
        )
        self.assertEqual(response.status_code, 302, getattr(response, "context", ""))
        self.assertEqual(
            core_models.Note.objects.get().child.household, child.household
        )

    def test_a_weak_password_is_refused(self):
        self.sign_up()
        link = path_of(link_in(mail.outbox[0]))
        response = self.client.post(link, {"password1": "12345", "password2": "12345"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="mia@example.com").exists())

    def test_the_two_passwords_must_match(self):
        self.sign_up()
        link = path_of(link_in(mail.outbox[0]))
        response = self.client.post(
            link, {"password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD + "x"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="mia@example.com").exists())

    def test_a_forged_or_expired_link_is_refused(self):
        response = self.client.get(reverse("nesture:signup-verify", args=["nope"]))
        self.assertEqual(response.status_code, 400)
        self.sign_up()
        link = path_of(link_in(mail.outbox[0]))
        with mock.patch("nesture.account_views.SIGNUP_MAX_AGE", -1):
            self.assertEqual(self.client.get(link).status_code, 400)
            response = self.client.post(
                link, {"password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD}
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email="mia@example.com").exists())

    def test_a_link_made_for_another_purpose_is_refused(self):
        token = signing.dumps(
            {"email": "x@example.com", "name": "X", "household": "H"}, salt="other"
        )
        response = self.client.get(reverse("nesture:signup-verify", args=[token]))
        self.assertEqual(response.status_code, 400)

    def test_an_address_that_has_an_account_gets_an_email_and_the_same_page(self):
        self.make_user("mia@example.com")
        response = self.sign_up(email="Mia@Example.com")
        self.assertRedirects(response, reverse("nesture:signup-sent"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("already have", mail.outbox[0].subject)
        self.assertNotIn("/signup/verify/", mail.outbox[0].body)
        self.assertEqual(
            User.objects.filter(email__iexact="mia@example.com").count(), 1
        )

    def test_a_link_cannot_be_used_twice(self):
        self.sign_up()
        link = path_of(link_in(mail.outbox[0]))
        data = {"password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD}
        self.client.post(link, data)
        other = Client()
        response = other.post(link, data)
        self.assertRedirects(response, reverse("nesture:login"))
        self.assertEqual(User.objects.filter(email="mia@example.com").count(), 1)
        self.assertEqual(Household.objects.filter(name="The Smiths").count(), 1)

    def test_addresses_are_unique_whatever_the_capitalization(self):
        from django.db import IntegrityError, transaction

        self.make_user("mia@example.com")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(username="other", email="MIA@example.com")

    def test_sign_up_is_rate_limited(self):
        for number in range(5):
            response = self.sign_up(email=f"p{number}@example.com")
            self.assertEqual(response.status_code, 302)
        response = self.sign_up(email="p9@example.com")
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)

    def test_one_address_cannot_be_flooded_with_sign_up_mail(self):
        for number in range(3):
            self.sign_up()
        response = self.sign_up()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), 3)


class LoginTests(AccountTestCase):
    def test_login_with_email_any_capitalization(self):
        user = self.make_user("mia@example.com")
        response = self.client.post(
            reverse("nesture:login"),
            {"username": "MIA@example.com", "password": GOOD_PASSWORD},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_login_with_username_still_works(self):
        user = self.make_user(
            "mia@example.com",
        )
        user.username = "mia"
        user.save()
        response = self.client.post(
            reverse("nesture:login"), {"username": "mia", "password": GOOD_PASSWORD}
        )
        self.assertEqual(response.status_code, 302)

    def test_a_wrong_password_does_not_log_in(self):
        self.make_user("mia@example.com")
        response = self.client.post(
            reverse("nesture:login"),
            {"username": "mia@example.com", "password": "wrong"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_the_admin_login_page_leads_to_the_normal_one(self):
        response = self.client.get("/admin/login/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("nesture:login")))

    @override_settings(AXES_ENABLED=True)
    def test_repeated_failures_lock_the_account(self):
        self.make_user("mia@example.com")
        for _ in range(8):
            self.client.post(
                reverse("nesture:login"),
                {"username": "mia@example.com", "password": "wrong"},
            )
        response = self.client.post(
            reverse("nesture:login"),
            {"username": "mia@example.com", "password": GOOD_PASSWORD},
        )
        self.assertNotIn("_auth_user_id", self.client.session)


class PasswordResetTests(AccountTestCase):
    def test_reset_mail_is_sent_and_rate_limited(self):
        self.make_user("mia@example.com")
        url = reverse("nesture:password_reset")
        for _ in range(3):
            response = self.client.post(url, {"email": "mia@example.com"})
            self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 3)
        response = self.client.post(url, {"email": "mia@example.com"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), 3)

    def test_unknown_address_gets_the_same_answer(self):
        response = self.client.post(
            reverse("nesture:password_reset"), {"email": "nobody@example.com"}
        )
        self.assertRedirects(response, reverse("nesture:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)


class InvitationTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@example.com")
        self.household = self.owner.memberships.get().household
        self.client = self.login(self.owner)

    def invite(self, email="sam@example.com", role=Membership.CAREGIVER):
        return self.client.post(
            reverse("nesture:members"), {"email": email, "role": role}
        )

    def test_an_owner_invites_and_the_link_is_emailed(self):
        response = self.invite()
        self.assertRedirects(response, reverse("nesture:members"))
        invitation = Invitation.objects.get()
        self.assertEqual(invitation.household, self.household)
        self.assertEqual(invitation.role, Membership.CAREGIVER)
        self.assertEqual(mail.outbox[0].to, ["sam@example.com"])
        token = link_in(mail.outbox[0]).rstrip("/").rsplit("/", 1)[1]
        # Only a hash is stored.
        self.assertNotEqual(invitation.token_hash, token)
        self.assertEqual(Invitation.by_token(token), invitation)

    def test_a_new_person_accepts_and_gets_an_account(self):
        self.invite()
        link = path_of(link_in(mail.outbox[0]))
        sam = Client()
        self.assertEqual(sam.get(link).status_code, 200)
        response = sam.post(
            link,
            {"name": "Sam", "password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD},
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="sam@example.com")
        self.assertEqual(user.first_name, "Sam")
        membership = user.memberships.get()
        self.assertEqual(membership.household, self.household)
        self.assertEqual(membership.role, Membership.CAREGIVER)
        invitation = Invitation.objects.get()
        self.assertEqual(invitation.accepted_by, user)
        self.assertFalse(invitation.is_usable)
        self.assertEqual(sam.session["_auth_user_id"], str(user.pk))
        # A caregiver can add entries but cannot manage the household.
        self.assertEqual(sam.get(reverse("core:child-list")).status_code, 200)
        self.assertEqual(sam.get(reverse("nesture:members")).status_code, 403)

    def test_an_invitation_cannot_be_used_twice(self):
        self.invite()
        link = path_of(link_in(mail.outbox[0]))
        data = {"name": "Sam", "password1": GOOD_PASSWORD, "password2": GOOD_PASSWORD}
        Client().post(link, data)
        response = Client().get(link)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Membership.objects.filter(household=self.household).count(), 2)

    def test_an_existing_user_logs_in_to_accept(self):
        sam = self.make_user("sam@example.com")
        self.invite()
        link = path_of(link_in(mail.outbox[0]))
        client = Client()
        response = client.get(link)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("nesture:login"), response["Location"])
        self.login(sam, client)
        self.assertEqual(client.get(link).status_code, 200)
        response = client.post(link)
        self.assertRedirects(
            response, reverse("nesture:root-router"), fetch_redirect_response=False
        )
        self.assertEqual(
            sam.memberships.get(household=self.household).role, Membership.CAREGIVER
        )
        # Their own household stays; they now belong to two.
        self.assertEqual(sam.memberships.count(), 2)
        self.assertEqual(client.session["household_id"], self.household.pk)

    def test_the_wrong_account_cannot_accept(self):
        other = self.make_user("other@example.com")
        self.invite()
        link = path_of(link_in(mail.outbox[0]))
        client = self.login(other, Client())
        self.assertEqual(client.post(link).status_code, 403)
        self.assertFalse(other.memberships.filter(household=self.household).exists())
        self.assertTrue(Invitation.objects.get().is_usable)

    def test_an_expired_invitation_is_refused(self):
        self.invite()
        link = path_of(link_in(mail.outbox[0]))
        Invitation.objects.update(expires=timezone.now() - timezone.timedelta(days=1))
        self.assertEqual(Client().get(link).status_code, 400)

    def test_a_withdrawn_invitation_is_refused(self):
        self.invite()
        link = path_of(link_in(mail.outbox[0]))
        invitation = Invitation.objects.get()
        response = self.client.post(
            reverse("nesture:invitation-revoke", args=[invitation.pk])
        )
        self.assertRedirects(response, reverse("nesture:members"))
        self.assertEqual(Client().get(link).status_code, 400)

    def test_inviting_again_replaces_the_link(self):
        self.invite()
        old = path_of(link_in(mail.outbox[0]))
        self.invite(role=Membership.READ_ONLY)
        new = path_of(link_in(mail.outbox[1]))
        self.assertNotEqual(old, new)
        self.assertEqual(Invitation.objects.count(), 1)
        self.assertEqual(Invitation.objects.get().role, Membership.READ_ONLY)
        self.assertEqual(Client().get(old).status_code, 400)
        self.assertNotEqual(Client().get(new).status_code, 400)

    def test_resend_gives_a_new_link(self):
        self.invite()
        invitation = Invitation.objects.get()
        self.client.post(reverse("nesture:invitation-resend", args=[invitation.pk]))
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            Client().get(path_of(link_in(mail.outbox[0]))).status_code, 400
        )

    def test_cannot_invite_a_current_member(self):
        self.invite(email="OWNER@example.com")
        self.assertEqual(Invitation.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_only_owners_manage_members(self):
        for role in (Membership.CAREGIVER, Membership.READ_ONLY):
            member = self.make_user(f"{role}@example.com", role, self.household)
            client = self.login(member, Client())
            self.assertEqual(client.get(reverse("nesture:members")).status_code, 403)
            response = client.post(
                reverse("nesture:members"), {"email": "x@example.com", "role": "owner"}
            )
            self.assertEqual(response.status_code, 403)
        self.assertEqual(Invitation.objects.count(), 0)

    def test_an_owner_of_another_household_cannot_touch_these_members(self):
        stranger = self.make_user("stranger@example.com")
        client = self.login(stranger, Client())
        membership = self.owner.memberships.get()
        for name in ("member-role", "member-remove"):
            response = client.post(
                reverse(f"nesture:{name}", args=[membership.pk]), {"role": "read_only"}
            )
            self.assertEqual(response.status_code, 404)
        self.invite()
        invitation = Invitation.objects.get()
        for name in ("invitation-revoke", "invitation-resend"):
            response = client.post(reverse(f"nesture:{name}", args=[invitation.pk]))
            self.assertEqual(response.status_code, 404)
        membership.refresh_from_db()
        self.assertTrue(membership.is_owner)
        self.assertTrue(Invitation.objects.get().is_usable)

    def test_change_role_and_remove(self):
        sam = self.make_user("sam@example.com", Membership.CAREGIVER, self.household)
        membership = sam.memberships.get()
        self.client.post(
            reverse("nesture:member-role", args=[membership.pk]), {"role": "read_only"}
        )
        membership.refresh_from_db()
        self.assertEqual(membership.role, Membership.READ_ONLY)
        self.client.post(reverse("nesture:member-remove", args=[membership.pk]))
        self.assertFalse(Membership.objects.filter(pk=membership.pk).exists())
        # The account itself is kept.
        self.assertTrue(User.objects.filter(pk=sam.pk).exists())

    def test_the_last_owner_cannot_be_demoted_or_removed(self):
        membership = self.owner.memberships.get()
        self.client.post(
            reverse("nesture:member-role", args=[membership.pk]), {"role": "caregiver"}
        )
        self.client.post(reverse("nesture:member-remove", args=[membership.pk]))
        membership.refresh_from_db()
        self.assertTrue(membership.is_owner)

    def test_with_a_second_owner_the_first_can_step_down(self):
        second = self.make_user("two@example.com", Membership.OWNER, self.household)
        membership = self.owner.memberships.get()
        self.client.post(
            reverse("nesture:member-role", args=[membership.pk]), {"role": "caregiver"}
        )
        membership.refresh_from_db()
        self.assertEqual(membership.role, Membership.CAREGIVER)
        self.assertTrue(second.memberships.get().is_owner)

    def test_leaving_a_household(self):
        sam = self.make_user("sam@example.com", Membership.CAREGIVER, self.household)
        client = self.login(sam, Client())
        client.post(reverse("nesture:household-leave"))
        self.assertFalse(sam.memberships.filter(household=self.household).exists())

    def test_the_last_owner_cannot_leave(self):
        self.client.post(reverse("nesture:household-leave"))
        self.assertTrue(
            self.owner.memberships.filter(household=self.household).exists()
        )

    def test_inviting_is_rate_limited(self):
        with override_settings(RATE_LIMITS={**settings.RATE_LIMITS, "invite": (2, 60)}):
            self.invite("a@example.com")
            self.invite("b@example.com")
            self.assertEqual(self.invite("c@example.com").status_code, 429)
        self.assertEqual(Invitation.objects.count(), 2)


class RolePermissionTests(AccountTestCase):
    """Permissions follow the role in the household being used."""

    def test_roles_in_different_households_do_not_mix(self):
        mine = Household.objects.create(name="mine")
        other = Household.objects.create(name="other")
        user = User.objects.create_user(
            username="u@example.com", email="u@example.com", password=GOOD_PASSWORD
        )
        Membership.objects.create(user=user, household=mine, role=Membership.OWNER)
        Membership.objects.create(user=user, household=other, role=Membership.READ_ONLY)
        client = self.login(user)
        for household, can_add in ((mine, True), (other, False)):
            session = client.session
            session["household_id"] = household.pk
            session.save()
            response = client.get(reverse("core:child-add"))
            self.assertEqual(response.status_code, 200 if can_add else 403)

    def test_owner_caregiver_and_read_only(self):
        household = Household.objects.create(name="h")
        expectations = {
            Membership.OWNER: ("core.add_child", "core.delete_feeding", "core.add_tag"),
            Membership.CAREGIVER: ("core.add_feeding", "core.change_feeding"),
            Membership.READ_ONLY: ("core.view_feeding",),
        }
        denied = {
            Membership.OWNER: (),
            Membership.CAREGIVER: ("core.add_child", "core.delete_feeding"),
            Membership.READ_ONLY: ("core.add_feeding", "core.change_feeding"),
        }
        for role, allowed in expectations.items():
            user = self.make_user(f"{role}@example.com", role, household)
            membership = user.memberships.get()
            permissions.activate(membership)
            try:
                for perm in allowed:
                    self.assertTrue(user.has_perm(perm), (role, perm))
                for perm in denied[role]:
                    self.assertFalse(user.has_perm(perm), (role, perm))
            finally:
                permissions.clear()

    def test_without_an_active_membership_nothing_is_granted(self):
        user = self.make_user("u@example.com")
        self.assertFalse(User.objects.get(pk=user.pk).has_perm("core.add_child"))

    def test_someone_else_membership_grants_nothing(self):
        a = self.make_user("a@example.com")
        b = self.make_user("b@example.com", Membership.READ_ONLY)
        permissions.activate(b.memberships.get())
        try:
            self.assertFalse(User.objects.get(pk=a.pk).has_perm("core.add_child"))
        finally:
            permissions.clear()

    def test_staff_do_not_get_tenant_permissions_from_a_role(self):
        user = self.make_user("a@example.com", Membership.READ_ONLY)
        permissions.activate(user.memberships.get())
        try:
            self.assertFalse(user.has_perm("auth.add_user"))
        finally:
            permissions.clear()


class EmailChangeTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user("mia@example.com")
        self.client = self.login(self.user)

    def ask(self, email="new@example.com", password=GOOD_PASSWORD):
        return self.client.post(
            reverse("nesture:email-change"), {"email": email, "password": password}
        )

    def test_change_needs_the_password(self):
        self.ask(password="wrong")
        self.assertEqual(len(mail.outbox), 0)

    def test_the_link_goes_to_the_new_address_and_confirms_it(self):
        self.ask()
        self.assertEqual(mail.outbox[0].to, ["new@example.com"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "mia@example.com")
        link = path_of(link_in(mail.outbox[0]))
        self.assertEqual(self.client.get(link).status_code, 200)
        self.client.post(link)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.com")
        # The username followed the address, and the old address was told.
        self.assertEqual(self.user.username, "new@example.com")
        self.assertEqual(mail.outbox[1].to, ["mia@example.com"])

    def test_a_username_that_was_not_the_email_stays(self):
        self.user.username = "mia"
        self.user.save()
        self.ask()
        self.client.post(path_of(link_in(mail.outbox[0])))
        self.user.refresh_from_db()
        self.assertEqual(
            (self.user.username, self.user.email), ("mia", "new@example.com")
        )

    def test_an_address_in_use_is_refused(self):
        self.make_user("taken@example.com")
        self.ask(email="TAKEN@example.com")
        self.assertEqual(len(mail.outbox), 0)

    def test_another_account_cannot_use_the_link(self):
        self.ask()
        link = path_of(link_in(mail.outbox[0]))
        other = self.make_user("other@example.com")
        client = self.login(other, Client())
        self.assertEqual(client.post(link).status_code, 400)
        other.refresh_from_db()
        self.assertEqual(other.email, "other@example.com")

    def test_the_link_expires(self):
        self.ask()
        link = path_of(link_in(mail.outbox[0]))
        with mock.patch("nesture.account_views.EMAIL_CHANGE_MAX_AGE", -1):
            self.assertEqual(self.client.post(link).status_code, 400)

    def test_the_address_taken_in_between_is_refused(self):
        self.ask()
        link = path_of(link_in(mail.outbox[0]))
        self.make_user("new@example.com")
        self.client.post(link)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "mia@example.com")


class AccountDeletionTests(AccountTestCase):
    def test_deleting_removes_a_household_nobody_else_is_in(self):
        user = self.make_user("mia@example.com")
        household = user.memberships.get().household
        core_models.Child.objects.create(
            first_name="B",
            last_name="S",
            birth_date=timezone.localdate(),
            household=household,
        )
        client = self.login(user)
        response = client.post(
            reverse("nesture:user-delete-account"), {"password": GOOD_PASSWORD}
        )
        self.assertRedirects(
            response, reverse("nesture:login"), fetch_redirect_response=False
        )
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(Household.objects.filter(pk=household.pk).exists())
        self.assertFalse(core_models.Child.objects.filter(first_name="B").exists())

    def test_the_password_is_needed(self):
        user = self.make_user("mia@example.com")
        client = self.login(user)
        client.post(reverse("nesture:user-delete-account"), {"password": "wrong"})
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_a_household_with_others_survives_a_caregiver_leaving(self):
        owner = self.make_user("o@example.com")
        household = owner.memberships.get().household
        sam = self.make_user("sam@example.com", Membership.CAREGIVER, household)
        client = self.login(sam)
        client.post(reverse("nesture:user-delete-account"), {"password": GOOD_PASSWORD})
        self.assertFalse(User.objects.filter(pk=sam.pk).exists())
        self.assertTrue(Household.objects.filter(pk=household.pk).exists())

    def test_the_only_owner_must_hand_over_first(self):
        owner = self.make_user("o@example.com")
        household = owner.memberships.get().household
        self.make_user("sam@example.com", Membership.CAREGIVER, household)
        client = self.login(owner)
        client.post(reverse("nesture:user-delete-account"), {"password": GOOD_PASSWORD})
        self.assertTrue(User.objects.filter(pk=owner.pk).exists())
        self.assertTrue(Household.objects.filter(pk=household.pk).exists())

    def test_an_owner_with_a_co_owner_can_delete(self):
        owner = self.make_user("o@example.com")
        household = owner.memberships.get().household
        self.make_user("two@example.com", Membership.OWNER, household)
        client = self.login(owner)
        client.post(reverse("nesture:user-delete-account"), {"password": GOOD_PASSWORD})
        self.assertFalse(User.objects.filter(pk=owner.pk).exists())
        self.assertTrue(Household.objects.filter(pk=household.pk).exists())

    def test_staff_cannot_delete_themselves_here(self):
        staff = self.make_user("s@example.com", is_staff=True)
        client = self.login(staff)
        client.post(reverse("nesture:user-delete-account"), {"password": GOOD_PASSWORD})
        self.assertTrue(User.objects.filter(pk=staff.pk).exists())

    def test_deleting_also_ends_the_session(self):
        user = self.make_user("mia@example.com")
        client = self.login(user)
        client.post(reverse("nesture:user-delete-account"), {"password": GOOD_PASSWORD})
        self.assertEqual(client.get(reverse("core:child-list")).status_code, 302)


class ApiTokenTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user("mia@example.com")
        self.client = self.login(self.user)
        self.api = APIClient()

    def make_token(self, name="Phone"):
        response = self.client.post(reverse("nesture:tokens"), {"name": name})
        self.assertEqual(response.status_code, 200)
        return response.context["new_key"]

    def test_the_key_is_shown_once_and_stored_hashed(self):
        key = self.make_token()
        self.assertTrue(key.startswith("nst_"))
        token = ApiToken.objects.get()
        self.assertNotIn(key, token.key_hash)
        self.assertNotContains(self.client.get(reverse("nesture:tokens")), key)
        self.assertContains(self.client.get(reverse("nesture:tokens")), "Phone")

    def test_a_token_works_on_the_api(self):
        key = self.make_token()
        response = self.api.get("/api/children/", HTTP_AUTHORIZATION=f"Token {key}")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(ApiToken.objects.get().last_used)

    def test_a_revoked_token_stops_working(self):
        key = self.make_token()
        token = ApiToken.objects.get()
        self.client.post(reverse("nesture:token-revoke", args=[token.pk]))
        response = self.api.get("/api/children/", HTTP_AUTHORIZATION=f"Token {key}")
        self.assertEqual(response.status_code, 403)

    def test_one_cannot_revoke_anothers_token(self):
        other = self.make_user("o@example.com")
        token, _ = ApiToken.issue(other, "theirs")
        response = self.client.post(reverse("nesture:token-revoke", args=[token.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(ApiToken.objects.filter(pk=token.pk).exists())

    def test_the_legacy_key_is_listed_and_revocable(self):
        legacy = Token.objects.create(user=self.user)
        response = self.client.get(reverse("nesture:tokens"))
        self.assertContains(response, "Default key")
        self.assertEqual(
            self.api.get(
                "/api/children/", HTTP_AUTHORIZATION=f"Token {legacy.key}"
            ).status_code,
            200,
        )
        self.client.post(reverse("nesture:token-revoke-default"))
        self.assertEqual(
            self.api.get(
                "/api/children/", HTTP_AUTHORIZATION=f"Token {legacy.key}"
            ).status_code,
            403,
        )

    def test_a_deactivated_user_token_is_refused(self):
        key = self.make_token()
        self.user.is_active = False
        self.user.save()
        response = self.api.get("/api/children/", HTTP_AUTHORIZATION=f"Token {key}")
        self.assertEqual(response.status_code, 403)

    def test_guessing_keys_is_rate_limited(self):
        with override_settings(
            RATE_LIMITS={
                **settings.RATE_LIMITS,
                "api-token-failure": (3, 60),
            }
        ):
            for _ in range(3):
                response = self.api.get(
                    "/api/children/", HTTP_AUTHORIZATION="Token nope"
                )
                self.assertEqual(response.status_code, 403)
            response = self.api.get("/api/children/", HTTP_AUTHORIZATION="Token nope")
            self.assertEqual(response.status_code, 429)
            # Even a good key waits, from the same address.
            key = self.make_token()
            response = self.api.get("/api/children/", HTTP_AUTHORIZATION=f"Token {key}")
            self.assertEqual(response.status_code, 429)


class TotpTests(TestCase):
    # RFC 6238 appendix B, SHA-1, 8 digits there; the last 6 digits are ours.
    SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"

    def test_rfc_6238_vectors(self):
        for timestamp, code in (
            (59, "287082"),
            (1111111109, "081804"),
            (1111111111, "050471"),
            (1234567890, "005924"),
            (2000000000, "279037"),
        ):
            self.assertEqual(totp.code_at(self.SECRET, timestamp), code)

    def test_verify_allows_a_little_drift_and_refuses_reuse(self):
        counter = totp.verify(self.SECRET, "287082", timestamp=59)
        self.assertEqual(counter, 1)
        self.assertEqual(totp.verify(self.SECRET, "287082", timestamp=59 + 30), 1)
        self.assertIsNone(totp.verify(self.SECRET, "287082", timestamp=59 + 90))
        self.assertIsNone(
            totp.verify(self.SECRET, "287082", last_counter=1, timestamp=59)
        )
        self.assertIsNone(totp.verify(self.SECRET, "000000", timestamp=59))
        self.assertIsNone(totp.verify(self.SECRET, "abc", timestamp=59))

    def test_provisioning_uri(self):
        uri = totp.provisioning_uri("mia@example.com", "ABC")
        self.assertTrue(uri.startswith("otpauth://totp/Nesture%3Amia%40example.com?"))
        self.assertIn("secret=ABC", uri)


class TwoFactorTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user("mia@example.com")

    def enable(self):
        client = self.login(self.user, Client())
        client.get(reverse("nesture:two-factor-setup"))
        device = TotpDevice.objects.get(user=self.user)
        response = client.post(
            reverse("nesture:two-factor-setup"), {"code": totp.code_at(device.secret)}
        )
        self.assertEqual(response.status_code, 200)
        device.refresh_from_db()
        self.assertTrue(device.is_confirmed)
        return response.context["codes"], device

    def next_code(self, device):
        """A valid code for a step after the last one used."""
        counter = device.last_counter + 1
        return totp._code(device.secret, counter), counter

    def test_setup_shows_a_qr_code_and_recovery_codes(self):
        client = self.login(self.user, Client())
        response = client.get(reverse("nesture:two-factor-setup"))
        self.assertContains(response, TotpDevice.objects.get().secret)
        self.assertContains(response, "<svg")
        codes, _ = self.enable()
        self.assertEqual(len(codes), 8)
        self.assertEqual(RecoveryCode.objects.filter(user=self.user).count(), 8)
        self.assertFalse(RecoveryCode.objects.filter(code_hash__in=codes).exists())

    def test_a_wrong_code_does_not_enable_it(self):
        client = self.login(self.user, Client())
        client.get(reverse("nesture:two-factor-setup"))
        client.post(reverse("nesture:two-factor-setup"), {"code": "000000"})
        self.assertFalse(TotpDevice.objects.get().is_confirmed)

    def test_logging_in_then_asks_for_a_code(self):
        _, device = self.enable()
        client = Client()
        response = client.post(
            reverse("nesture:login"),
            {"username": "mia@example.com", "password": GOOD_PASSWORD},
        )
        self.assertRedirects(
            response, reverse("nesture:login-verify"), fetch_redirect_response=False
        )
        # Not logged in yet.
        self.assertNotIn("_auth_user_id", client.session)
        self.assertEqual(
            client.get(reverse("nesture:household-settings")).status_code, 302
        )
        code, _counter = self.next_code(device)
        response = client.post(reverse("nesture:login-verify"), {"code": code})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.session["_auth_user_id"], str(self.user.pk))

    def test_a_code_cannot_be_used_twice(self):
        _, device = self.enable()
        code, counter = self.next_code(device)
        for expected in (302, 200):
            client = Client()
            client.post(
                reverse("nesture:login"),
                {"username": "mia@example.com", "password": GOOD_PASSWORD},
            )
            with mock.patch("nesture.totp.counter_for", return_value=counter):
                response = client.post(reverse("nesture:login-verify"), {"code": code})
            self.assertEqual(response.status_code, expected)

    def test_a_wrong_code_is_refused(self):
        self.enable()
        client = Client()
        client.post(
            reverse("nesture:login"),
            {"username": "mia@example.com", "password": GOOD_PASSWORD},
        )
        response = client.post(reverse("nesture:login-verify"), {"code": "123456"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", client.session)

    def test_a_recovery_code_works_once(self):
        codes, _ = self.enable()
        for expected in (302, 200):
            client = Client()
            client.post(
                reverse("nesture:login"),
                {"username": "mia@example.com", "password": GOOD_PASSWORD},
            )
            response = client.post(reverse("nesture:login-verify"), {"code": codes[0]})
            self.assertEqual(response.status_code, expected)

    def test_guessing_codes_is_rate_limited(self):
        self.enable()
        cache.clear()
        client = Client()
        client.post(
            reverse("nesture:login"),
            {"username": "mia@example.com", "password": GOOD_PASSWORD},
        )
        statuses = [
            client.post(
                reverse("nesture:login-verify"), {"code": f"{n:06d}"}
            ).status_code
            for n in range(8)
        ]
        self.assertEqual(statuses[:5], [200] * 5)
        self.assertEqual(statuses[5], 429)
        # The password step has to be done again.
        self.assertEqual(client.get(reverse("nesture:login-verify")).status_code, 302)

    def test_the_code_page_without_a_password_step_goes_to_login(self):
        response = Client().get(reverse("nesture:login-verify"))
        self.assertRedirects(
            response, reverse("nesture:login"), fetch_redirect_response=False
        )

    def test_the_pending_login_expires(self):
        _, device = self.enable()
        client = Client()
        client.post(
            reverse("nesture:login"),
            {"username": "mia@example.com", "password": GOOD_PASSWORD},
        )
        session = client.session
        session["pre_2fa"]["at"] -= 3600
        session.save()
        code, _counter = self.next_code(device)
        response = client.post(reverse("nesture:login-verify"), {"code": code})
        self.assertRedirects(
            response, reverse("nesture:login"), fetch_redirect_response=False
        )

    def test_next_is_kept_but_only_on_this_site(self):
        _, device = self.enable()
        client = Client()
        client.post(
            reverse("nesture:login"),
            {
                "username": "mia@example.com",
                "password": GOOD_PASSWORD,
                "next": "https://evil.example/",
            },
        )
        code, _counter = self.next_code(device)
        response = client.post(reverse("nesture:login-verify"), {"code": code})
        self.assertEqual(response["Location"], reverse("nesture:root-router"))

    def test_turn_off_needs_password_and_code(self):
        _, device = self.enable()
        client = self.login(self.user, Client())
        client.post(
            reverse("nesture:two-factor-disable"),
            {"password": "wrong", "code": self.next_code(device)[0]},
        )
        self.assertTrue(TotpDevice.objects.filter(user=self.user).exists())
        code, counter = self.next_code(device)
        with mock.patch("nesture.totp.counter_for", return_value=counter):
            client.post(
                reverse("nesture:two-factor-disable"),
                {"password": GOOD_PASSWORD, "code": code},
            )
        self.assertFalse(TotpDevice.objects.filter(user=self.user).exists())
        self.assertFalse(RecoveryCode.objects.filter(user=self.user).exists())

    def test_new_recovery_codes_replace_the_old(self):
        codes, device = self.enable()
        client = self.login(self.user, Client())
        code, counter = self.next_code(device)
        with mock.patch("nesture.totp.counter_for", return_value=counter):
            response = client.post(
                reverse("nesture:two-factor-recovery"),
                {"password": GOOD_PASSWORD, "code": code},
            )
        new = response.context["codes"]
        self.assertEqual(len(new), 8)
        self.assertFalse(RecoveryCode.consume(self.user, codes[0]))
        self.assertTrue(RecoveryCode.consume(self.user, new[0]))

    @override_settings(REQUIRE_2FA_FOR_STAFF=True)
    def test_staff_without_two_factor_are_sent_to_set_it_up(self):
        staff = self.make_user("staff@example.com", is_staff=True)
        client = self.login(staff, Client())
        for url in (
            reverse("nesture:user-list"),
            reverse("core:child-list"),
            "/admin/",
        ):
            response = client.get(url)
            self.assertRedirects(
                response,
                reverse("nesture:two-factor-setup"),
                fetch_redirect_response=False,
            )
        self.assertEqual(
            client.get(reverse("nesture:two-factor-setup")).status_code, 200
        )
        self.assertEqual(client.get("/api/children/").status_code, 200)

    @override_settings(REQUIRE_2FA_FOR_STAFF=True)
    def test_staff_with_two_factor_get_in_and_cannot_turn_it_off(self):
        staff = self.make_user("staff@example.com", is_staff=True)
        self.user = staff
        _, device = self.enable()
        client = self.login(staff, Client())
        self.assertEqual(client.get(reverse("nesture:user-list")).status_code, 200)
        code, counter = self.next_code(device)
        with mock.patch("nesture.totp.counter_for", return_value=counter):
            client.post(
                reverse("nesture:two-factor-disable"),
                {"password": GOOD_PASSWORD, "code": code},
            )
        self.assertTrue(TotpDevice.objects.filter(user=staff).exists())

    @override_settings(REQUIRE_2FA_FOR_STAFF=False)
    def test_the_staff_requirement_can_be_off(self):
        staff = self.make_user("staff@example.com", is_staff=True)
        client = self.login(staff, Client())
        self.assertEqual(client.get(reverse("nesture:user-list")).status_code, 200)


class ClientAddressTests(TestCase):
    def request(self, **meta):
        return RequestFactory().get("/", **meta)

    def test_the_direct_address_by_default(self):
        request = self.request(REMOTE_ADDR="198.51.100.4")
        self.assertEqual(net.client_ip(request), "198.51.100.4")

    @override_settings(CLIENT_IP_HEADER="HTTP_X_FORWARDED_FOR", TRUSTED_PROXY_COUNT=1)
    def test_counts_proxies_from_the_right_so_a_forged_address_is_ignored(self):
        request = self.request(
            HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.7", REMOTE_ADDR="10.0.0.1"
        )
        self.assertEqual(net.client_ip(request), "203.0.113.7")

    @override_settings(CLIENT_IP_HEADER="HTTP_X_FORWARDED_FOR", TRUSTED_PROXY_COUNT=2)
    def test_two_proxies(self):
        request = self.request(
            HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.7, 10.1.1.1",
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(net.client_ip(request), "203.0.113.7")

    @override_settings(CLIENT_IP_HEADER="HTTP_X_FORWARDED_FOR", TRUSTED_PROXY_COUNT=1)
    def test_without_the_header_the_direct_address_is_used(self):
        request = self.request(REMOTE_ADDR="198.51.100.4")
        self.assertEqual(net.client_ip(request), "198.51.100.4")

    @override_settings(CLIENT_IP_HEADER="HTTP_X_FORWARDED_FOR", TRUSTED_PROXY_COUNT=1)
    def test_limits_follow_the_real_client_not_the_proxy(self):
        cache.clear()
        client = Client(REMOTE_ADDR="10.0.0.1")
        statuses = [
            client.post(
                reverse("nesture:signup"),
                {"name": "A", "email": f"a{n}@example.com", "household_name": "H"},
                HTTP_X_FORWARDED_FOR="198.51.100.1",
            ).status_code
            for n in range(6)
        ]
        self.assertEqual(statuses[-1], 429)
        # Another visitor behind the same proxy is not locked out.
        response = client.post(
            reverse("nesture:signup"),
            {"name": "A", "email": "z@example.com", "household_name": "H"},
            HTTP_X_FORWARDED_FOR="198.51.100.2",
        )
        self.assertEqual(response.status_code, 302)


class HostedProductTests(TestCase):
    def errors(self):
        return [e.id for e in run_checks() if e.id.startswith("nesture.")]

    def test_nothing_to_check_when_self_hosted(self):
        self.assertEqual(self.errors(), [])

    @override_settings(
        HOSTED_PRODUCT=True,
        REVERSE_PROXY_AUTH=False,
        ENABLE_HOME_ASSISTANT_SUPPORT=False,
        CREATE_DEFAULT_ADMIN=False,
        REQUIRE_2FA_FOR_STAFF=True,
    )
    def test_a_safe_hosted_configuration_passes(self):
        self.assertEqual(self.errors(), [])

    @override_settings(HOSTED_PRODUCT=True, REVERSE_PROXY_AUTH=True)
    def test_reverse_proxy_auth_is_refused_when_hosted(self):
        self.assertIn("nesture.E001", self.errors())

    @override_settings(HOSTED_PRODUCT=True, ENABLE_HOME_ASSISTANT_SUPPORT=True)
    def test_home_assistant_is_refused_when_hosted(self):
        self.assertIn("nesture.E001", self.errors())

    @override_settings(HOSTED_PRODUCT=True, CREATE_DEFAULT_ADMIN=True)
    def test_default_admin_is_refused_when_hosted(self):
        self.assertIn("nesture.E001", self.errors())

    @override_settings(HOSTED_PRODUCT=True, REQUIRE_2FA_FOR_STAFF=False)
    def test_staff_two_factor_is_required_when_hosted(self):
        self.assertIn("nesture.E002", self.errors())

    def test_the_default_admin_is_only_made_when_asked(self):
        User.objects.all().delete()
        with override_settings(CREATE_DEFAULT_ADMIN=False):
            call_command("migrate", verbosity=0)
        self.assertFalse(User.objects.filter(username="admin").exists())
        with override_settings(CREATE_DEFAULT_ADMIN=True):
            call_command("migrate", verbosity=0)
        self.assertTrue(User.objects.filter(username="admin").exists())
