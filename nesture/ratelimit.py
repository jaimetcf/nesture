# -*- coding: utf-8 -*-
"""
Rate limits for the things an anonymous visitor can trigger: signing up,
resetting a password, accepting an invitation, guessing a second factor or an
API token. Logging in has its own lockout (django-axes).

A limit is "this many attempts within this many seconds", counted in the
cache, per client address and, where it makes sense, per account or email
address as well. The limits are in ``settings.RATE_LIMITS``.
"""

import hashlib
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render

from nesture.net import client_ip


class RateLimited(Exception):
    def __init__(self, scope, wait):
        super().__init__(scope)
        self.scope = scope
        self.wait = wait


def _key(scope, identifier):
    digest = hashlib.sha256(str(identifier).lower().encode()).hexdigest()[:32]
    return f"ratelimit:{scope}:{digest}"


def hit(scope, identifier, limit=None, window=None):
    """
    Count an attempt and say whether it is within the limit.

    :param scope: a name in ``settings.RATE_LIMITS``.
    :param identifier: what is being limited, such as an address or an email.
    :return: True if the attempt is allowed, False if the limit is exceeded.
    """
    default_limit, default_window = settings.RATE_LIMITS[scope]
    limit = default_limit if limit is None else limit
    window = default_window if window is None else window
    key = _key(scope, identifier)
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:
        # Expired between add() and incr().
        cache.set(key, 1, window)
        count = 1
    return count <= limit


def exceeded(scope, identifier):
    """Whether the limit is already used up, without counting another attempt."""
    limit, _ = settings.RATE_LIMITS[scope]
    return (cache.get(_key(scope, identifier)) or 0) >= limit


def reset(scope, identifier):
    cache.delete(_key(scope, identifier))


def check(request, scope, identifier=None):
    """
    Count an attempt from this client (and, if given, for ``identifier``) and
    raise `RateLimited` when either is over the limit.
    """
    ip_allowed = hit(scope, f"ip:{client_ip(request)}")
    other_allowed = True
    scope_other = f"{scope}-email"
    if identifier is not None and scope_other in settings.RATE_LIMITS:
        other_allowed = hit(scope_other, identifier)
    if not (ip_allowed and other_allowed):
        raise RateLimited(scope, settings.RATE_LIMITS[scope][1])


def limited(scope):
    """
    View decorator: refuse with 429 once the client's address is over the limit
    for ``scope``. Only POST requests count, so looking at a page is free.
    """

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method == "POST":
                try:
                    check(request, scope)
                except RateLimited as error:
                    return too_many(request, error.wait)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def too_many(request, wait):
    response = render(request, "error/429.html", {"wait": wait}, status=429)
    response["Retry-After"] = str(wait)
    return response
