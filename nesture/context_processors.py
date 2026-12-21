# -*- coding: utf-8 -*-
def household(request):
    """
    Makes the active household, and the others the user could switch to,
    available to templates.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {
        "household": getattr(request, "household", None),
        "membership": getattr(request, "membership", None),
        "memberships": user.memberships.select_related("household"),
    }
