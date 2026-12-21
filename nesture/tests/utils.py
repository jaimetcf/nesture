# -*- coding: utf-8 -*-
"""Helpers for tests that need households."""

from nesture.models import Household, Membership

DEFAULT_NAME = "Admin household"


def default_household():
    """
    The household most tests work in. It is the one `migrate` creates for the
    admin account and that the `tests.json` fixture puts its data in.
    """
    return Household.objects.get_or_create(name=DEFAULT_NAME)[0]


def join(user, household=None, role=Membership.OWNER):
    """Make ``user`` a member of ``household`` (the default one if omitted)."""
    return Membership.objects.update_or_create(
        user=user,
        household=household or default_household(),
        defaults={"role": role},
    )[0]


def role_for_group(key):
    """The membership role that goes with a user group setting name."""
    return Membership.READ_ONLY if key.startswith("READ_ONLY") else Membership.CAREGIVER
