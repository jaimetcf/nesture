# -*- coding: utf-8 -*-
"""
Refuses to start the hosted product with settings that only make sense for a
single family's own server.
"""

from django.conf import settings
from django.core.checks import Error, register


@register(deploy=False)
def hosted_product(app_configs, **kwargs):
    if not settings.HOSTED_PRODUCT:
        return []
    problems = {
        "REVERSE_PROXY_AUTH": (
            settings.REVERSE_PROXY_AUTH,
            "Reverse proxy authentication trusts a header that anyone could "
            "send to the hosted product.",
        ),
        "ENABLE_HOME_ASSISTANT_SUPPORT": (
            settings.ENABLE_HOME_ASSISTANT_SUPPORT,
            "Home Assistant support trusts headers that only a self-hosted "
            "add-on sets.",
        ),
        "CREATE_DEFAULT_ADMIN": (
            settings.CREATE_DEFAULT_ADMIN,
            "The default admin/admin account must never exist in the hosted "
            "product.",
        ),
    }
    errors = [
        Error(
            f"{name} must be off when HOSTED_PRODUCT is on.",
            hint=hint,
            id="nesture.E001",
        )
        for name, (enabled, hint) in problems.items()
        if enabled
    ]
    if not settings.REQUIRE_2FA_FOR_STAFF:
        errors.append(
            Error(
                "REQUIRE_2FA_FOR_STAFF must be on when HOSTED_PRODUCT is on.",
                hint="Staff can read every household's data.",
                id="nesture.E002",
            )
        )
    return errors
