# -*- coding: utf-8 -*-
from django.contrib.auth.mixins import (
    AccessMixin,
    LoginRequiredMixin as LoginRequiredMixInBase,
    PermissionRequiredMixin as PermissionRequiredMixinBase,
)
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

from nesture.tenancy import HouseholdQuerysetMixin, is_household_scoped


@method_decorator(never_cache, name="dispatch")
class LoginRequiredMixin(LoginRequiredMixInBase):
    pass


@method_decorator(never_cache, name="dispatch")
class PermissionRequiredMixin(HouseholdQuerysetMixin, PermissionRequiredMixinBase):
    """
    Requires the Django permissions of the view, and, for a view of tenant
    data, membership of the active household.

    A view is a tenant view when its model belongs to a household (or when
    ``tenant_view`` is set to True). For those:

    - the queryset is limited to the active household, so another household's
      objects are 404 rather than merely hidden;
    - the user's role in the household must allow the permissions as well, so
      a read-only member cannot add, change or delete.

    A user who belongs to no household is refused.
    """

    login_url = "/login"
    tenant_view = None

    def is_tenant_view(self):
        if self.tenant_view is not None:
            return self.tenant_view
        model = getattr(self, "model", None)
        return model is not None and is_household_scoped(model)

    def has_permission(self):
        if not super().has_permission():
            return False
        if not self.is_tenant_view():
            return True
        membership = getattr(self.request, "membership", None)
        if membership is None:
            return False
        return all(membership.allows(p) for p in self.get_permission_required())


@method_decorator(never_cache, name="dispatch")
class StaffOnlyMixin(AccessMixin):
    """
    Verify the current user is staff.
    """

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_staff:
            return self.handle_no_permission()
        return super().dispatch(request, *args, **kwargs)


class HouseholdRequiredMixin(AccessMixin):
    """
    For views of tenant data that are not tied to one model (the timeline and
    the dashboard): the user must have a household to look at.
    """

    def dispatch(self, request, *args, **kwargs):
        if (
            request.user.is_authenticated
            and getattr(request, "membership", None) is None
        ):
            return self.handle_no_permission()
        return super().dispatch(request, *args, **kwargs)


class OwnerRequiredMixin(AccessMixin):
    """The active household's owner only."""

    def dispatch(self, request, *args, **kwargs):
        membership = getattr(request, "membership", None)
        if membership is None or not membership.is_owner:
            return self.handle_no_permission()
        return super().dispatch(request, *args, **kwargs)
