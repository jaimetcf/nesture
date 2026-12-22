# -*- coding: utf-8 -*-
import ipaddress

from django.conf import settings


def client_ip(request, *args, **kwargs):
    """
    The address of the client that made the request.

    Rate limits and the login lockout are per address, so this has to be the
    real client and not the proxy in front of the server, and it must not be
    something the client can choose.

    ``CLIENT_IP_HEADER`` names where the address is. For ``REMOTE_ADDR`` that is
    the connection itself. For a forwarded-for header the client can send its
    own values, which the proxy then appends to, so only the entry added by the
    last ``TRUSTED_PROXY_COUNT`` proxies is believed: counting from the right,
    never taking the leftmost entry. Anything that is not an IP address falls
    back to ``REMOTE_ADDR``.

    ``*args`` and ``**kwargs`` let Axes call this as its client IP callable.
    """
    header = settings.CLIENT_IP_HEADER
    remote = request.META.get("REMOTE_ADDR", "")
    if header == "REMOTE_ADDR":
        return remote
    value = request.META.get(header, "")
    hops = [hop.strip() for hop in value.split(",") if hop.strip()]
    count = max(int(settings.TRUSTED_PROXY_COUNT), 1)
    if len(hops) < count:
        return remote
    candidate = hops[-count]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return remote
