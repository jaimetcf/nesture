# -*- coding: utf-8 -*-
"""
Tenant isolation.

A *household* is the tenant: everything a family records belongs to exactly one
household, and a user reaches it through a *membership*. This module holds the
pieces every other part of the application shares, so that the rule "only the
active household's rows" is written once:

- ``HouseholdQuerySet`` / ``HouseholdManager`` add ``for_household()``.
  A model names the path from itself to its household in ``household_lookup``
  (``"household"`` or, for entries, ``"child__household"``).
- ``resolve_membership()`` decides which of a user's households a request is
  about.
- ``HouseholdQuerysetMixin`` applies the filter in class based views, and
  ``scope_form_fields()`` applies it to every choice field of a form.

Nothing here filters implicitly. The default ``objects`` manager stays
unrestricted because migrations, management commands and the admin area need
the whole table. Code that serves a request has to go through
``for_household()``, and ``for_household(None)`` returns nothing, so a request
without a household fails closed.
"""

from django.db import models

SESSION_KEY = "household_id"
API_HEADER = "X-Household"


class HouseholdQuerySet(models.QuerySet):
    def for_household(self, household):
        """
        Keep only the rows that belong to ``household``.

        :param household: a Household, a household id, or None (which keeps
            nothing).
        """
        if household is None:
            return self.none()
        lookup = self.model.household_lookup
        return self.filter(**{lookup: household})


class HouseholdManager(models.Manager.from_queryset(HouseholdQuerySet)):
    pass


def is_household_scoped(model):
    return getattr(model, "household_lookup", None) is not None


def household_of(instance):
    """
    The household a tenant-owned instance belongs to, or None if not known yet.
    """
    lookup = instance.household_lookup
    value = instance
    for part in lookup.split("__"):
        value = getattr(value, part, None)
        if value is None:
            return None
    return value


def resolve_membership(user, requested_id=None):
    """
    Pick the membership a request is acting through.

    :param user: the authenticated user.
    :param requested_id: the household the client asked for (session value or
        header), if any. A household the user is not a member of is ignored
        rather than trusted, so a forged id selects nothing it should not.
    :return: a Membership, or None if the user belongs to no household.
    """
    from nesture.models import Membership

    if user is None or not user.is_authenticated:
        return None
    memberships = Membership.objects.filter(user=user).select_related("household")
    if requested_id not in (None, ""):
        try:
            requested = memberships.filter(household_id=int(requested_id)).first()
        except (TypeError, ValueError, OverflowError):
            requested = None
        if requested is not None:
            return requested
    return memberships.order_by("created", "id").first()


def scope_form_fields(form, household):
    """
    Limit every choice field of ``form`` that points at tenant data to
    ``household``, so a submitted id from another household is not a valid
    choice. Fields that point at users are limited to the household's members.
    """
    from django.contrib.auth import get_user_model

    for field in form.fields.values():
        queryset = getattr(field, "queryset", None)
        if queryset is None:
            continue
        model = queryset.model
        if is_household_scoped(model):
            field.queryset = queryset.for_household(household)
        elif model is get_user_model():
            field.queryset = queryset.filter(memberships__household=household)


class HouseholdQuerysetMixin:
    """
    For class based views: restrict ``get_queryset()`` to the active household.

    A view whose model is not tenant-owned is left alone.
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        if is_household_scoped(queryset.model):
            return queryset.for_household(getattr(self.request, "household", None))
        return queryset
