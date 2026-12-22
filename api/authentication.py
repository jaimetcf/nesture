from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import authentication, exceptions

from nesture import ratelimit
from nesture.models import ApiToken, access_expired
from nesture.net import client_ip

# Only touch the database about "last used" this often.
LAST_USED_INTERVAL = timezone.timedelta(minutes=5)


class TokenAuthentication(authentication.TokenAuthentication):
    """
    Token authentication for the tokens users make on their tokens page
    (stored hashed, revocable one by one) and for the single legacy key every
    user has. It also refuses users whose access has expired, and slows down
    anyone who keeps sending keys that do not exist.
    """

    def authenticate_credentials(self, key):
        token = ApiToken.by_key(key)
        if token is not None:
            user = token.user
            if not user.is_active:
                raise exceptions.AuthenticationFailed(_("User inactive or deleted."))
            now = timezone.now()
            if token.last_used is None or now - token.last_used > LAST_USED_INTERVAL:
                ApiToken.objects.filter(pk=token.pk).update(last_used=now)
        else:
            try:
                user, token = super().authenticate_credentials(key)
            except exceptions.AuthenticationFailed:
                self._count_failure()
                raise
        if access_expired(user):
            raise exceptions.AuthenticationFailed(_("Your access has expired."))
        return user, token

    def authenticate(self, request):
        self._request = request
        if ratelimit.exceeded("api-token-failure", f"ip:{client_ip(request)}"):
            raise exceptions.Throttled(
                wait=settings.RATE_LIMITS["api-token-failure"][1]
            )
        return super().authenticate(request)

    def _count_failure(self):
        ratelimit.hit("api-token-failure", f"ip:{client_ip(self._request)}")
