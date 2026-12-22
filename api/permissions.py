# -*- coding: utf-8 -*-
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import DjangoModelPermissions

from nesture import permissions
from nesture.tenancy import API_HEADER, is_household_scoped, resolve_membership


class NestureDjangoModelPermissions(DjangoModelPermissions):
    """
    Django model permissions, plus the household the request is about.

    Before the model permissions are checked this decides which household the
    request acts in and puts it on the request (``request.household`` and
    ``request.membership``). It is the user's first household unless the client
    names another with the ``X-Household`` header, and it is always one the
    user is a member of: naming any other household is refused outright instead
    of being quietly replaced by a default.

    For tenant data the user's role in that household must allow the method as
    well, so a read-only member can read but never write. A view can set
    ``owner_only = True`` to be restricted to the household's owner.
    """

    perms_map = {
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "OPTIONS": ["%(app_label)s.add_%(model_name)s"],
        "HEAD": [],
        "POST": ["%(app_label)s.add_%(model_name)s"],
        # 'PUT': ['%(app_label)s.change_%(model_name)s'],
        "PATCH": ["%(app_label)s.change_%(model_name)s"],
        "DELETE": ["%(app_label)s.delete_%(model_name)s"],
    }

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return super().has_permission(request, view)

        requested = request.headers.get(API_HEADER)
        membership = resolve_membership(user, requested)
        if requested not in (None, "") and (
            membership is None or str(membership.household_id) != requested.strip()
        ):
            raise PermissionDenied("You are not a member of that household.")
        request.membership = membership
        request.household = membership.household if membership else None
        # What the user may do is decided by their role in this household. The
        # middleware clears it when the request ends.
        permissions.activate(membership)

        if getattr(view, "owner_only", False):
            # Managing the household's people is the owner's right as such,
            # not something Django's model permissions on users decide.
            return membership is not None and membership.is_owner

        if not super().has_permission(request, view):
            return False
        if getattr(view, "_ignore_model_permissions", False):
            return True

        model = self._queryset(view).model
        if not (is_household_scoped(model) or getattr(view, "owner_only", False)):
            return True
        if membership is None:
            return False
        if getattr(view, "owner_only", False) and not membership.is_owner:
            return False
        return all(
            membership.allows(perm)
            for perm in self.get_required_permissions(request.method, model)
        )
