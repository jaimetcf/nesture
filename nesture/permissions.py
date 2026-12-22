# -*- coding: utf-8 -*-
"""
What a user may do comes from their role in the household they are acting in.

Django's own permissions belong to the user, once, for everything. A person who
is an owner in one household and a caregiver in another must not be able to do
the owner's things in the second, so for tenant data the permissions are worked
out from the *active* membership instead:

- owner: everything on the household's data, and its webhook endpoints;
- caregiver: what the self-hosted ``caregiver`` group has always been given;
- read-only: look, not change.

The reference tables (growth percentiles) are shared by everyone and nobody
can change them from here; every member can look at them.

`HouseholdRoleBackend` answers ``user.has_perm()`` from the membership that
`nesture.middleware.ActiveHousehold` (or the API permission class) put in
effect for the current request. It adds to what Django's ``ModelBackend``
grants from groups and individual permissions, so accounts an
administrator gave groups or individual permissions keep exactly those.
"""

import contextvars
from functools import lru_cache

from django.apps import apps

from nesture.tenancy import is_household_scoped

_active = contextvars.ContextVar("nesture_active_membership", default=None)

APPS = ("core", "webhooks")


def activate(membership):
    """Make ``membership`` the one permissions are answered for."""
    _active.set(membership)


def clear():
    """Stop answering from any membership. Called when a request ends."""
    _active.set(None)


def _actions(model):
    return [
        f"{action}_{model._meta.model_name}"
        for action in model._meta.default_permissions
    ] + [codename for codename, _ in model._meta.permissions]


@lru_cache(maxsize=None)
def role_permissions(role):
    """The permission names (``app.codename``) a role is granted."""
    from core.apps import CAREGIVER_ADD_CHANGE_MODELS, CAREGIVER_VIEW_MODELS
    from nesture.models import Membership

    granted = set()
    for app_label in APPS:
        for model in apps.get_app_config(app_label).get_models():
            name = model._meta.model_name
            tenant = is_household_scoped(model)
            if role == Membership.OWNER:
                if tenant:
                    granted.update(f"{app_label}.{code}" for code in _actions(model))
                elif app_label == "core":
                    granted.add(f"core.view_{name}")
            elif role == Membership.READ_ONLY:
                if app_label == "core":
                    granted.add(f"core.view_{name}")
            elif role == Membership.CAREGIVER and app_label == "core":
                if name in CAREGIVER_VIEW_MODELS or not tenant:
                    granted.add(f"core.view_{name}")
                if name in CAREGIVER_ADD_CHANGE_MODELS:
                    granted.add(f"core.add_{name}")
                    granted.add(f"core.change_{name}")
    # Everyone can read their own profile (the API's /profile endpoint).
    granted.add("nesture.view_settings")
    return frozenset(granted)


class HouseholdRoleBackend:
    """Grants permissions from the role of the active membership."""

    def authenticate(self, request, **credentials):
        return None

    def get_user(self, user_id):
        return None

    def _membership(self, user_obj):
        membership = _active.get()
        if (
            membership is None
            or not getattr(user_obj, "is_active", False)
            or membership.user_id != user_obj.pk
            or self._has_explicit_grants(user_obj)
        ):
            return None
        return membership

    @staticmethod
    def _has_explicit_grants(user_obj):
        """
        An account an administrator gave groups or individual permissions keeps
        exactly those (the self-hosted way of working). Accounts made by
        signing up or by an invitation have none and get their role's.
        """
        if not hasattr(user_obj, "_nesture_explicit_grants"):
            user_obj._nesture_explicit_grants = (
                user_obj.groups.exists() or user_obj.user_permissions.exists()
            )
        return user_obj._nesture_explicit_grants

    def has_perm(self, user_obj, perm, obj=None):
        membership = self._membership(user_obj)
        return membership is not None and perm in role_permissions(membership.role)

    def has_module_perms(self, user_obj, app_label):
        membership = self._membership(user_obj)
        if membership is None:
            return False
        prefix = f"{app_label}."
        return any(p.startswith(prefix) for p in role_permissions(membership.role))

    def get_all_permissions(self, user_obj, obj=None):
        membership = self._membership(user_obj)
        if membership is None:
            return set()
        return set(role_permissions(membership.role))
