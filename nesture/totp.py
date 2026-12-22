# -*- coding: utf-8 -*-
"""
Time-based one-time passwords (RFC 6238) for two-factor login, using only the
standard library. Works with any authenticator app (Google Authenticator,
1Password, Authy, ...).
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

DIGITS = 6
PERIOD = 30
ISSUER = "Nesture"


def generate_secret():
    """A new random secret, base32 as authenticator apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def _code(secret, counter):
    key = base64.b32decode(secret.encode("ascii"), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def counter_for(timestamp=None):
    return int((time.time() if timestamp is None else timestamp) // PERIOD)


def code_at(secret, timestamp=None):
    return _code(secret, counter_for(timestamp))


def verify(secret, code, last_counter=0, timestamp=None, window=1):
    """
    Check a code, allowing for a little clock drift (``window`` periods each
    way), and refusing a counter that was already used.

    :return: the counter the code matched, to be stored as the last used
        counter, or None if the code is wrong or was already used.
    """
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now = counter_for(timestamp)
    for counter in range(now - window, now + window + 1):
        if counter > last_counter and hmac.compare_digest(_code(secret, counter), code):
            return counter
    return None


def provisioning_uri(account, secret):
    """The ``otpauth://`` link an authenticator app reads from a QR code."""
    label = quote(f"{ISSUER}:{account}")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}"
        f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}"
    )
