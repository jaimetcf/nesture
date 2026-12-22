# -*- coding: utf-8 -*-
import datetime
import hashlib
import secrets
import zoneinfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models
from django.db.models.functions import Lower
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext_lazy

from rest_framework.authtoken.models import Token


class Settings(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    dashboard_refresh_rate = models.DurationField(
        verbose_name=_("Refresh rate"),
        help_text=_(
            "If supported by browser, the dashboard will only refresh when visible, and also when receiving focus."
        ),
        blank=True,
        null=True,
        default=timezone.timedelta(minutes=1),
        choices=[
            (None, _("disabled")),
            (
                timezone.timedelta(minutes=1),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 1)
                % {"minutes": 1},
            ),
            (
                timezone.timedelta(minutes=2),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 2)
                % {"minutes": 2},
            ),
            (
                timezone.timedelta(minutes=3),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 3)
                % {"minutes": 3},
            ),
            (
                timezone.timedelta(minutes=4),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 4)
                % {"minutes": 4},
            ),
            (
                timezone.timedelta(minutes=5),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 5)
                % {"minutes": 5},
            ),
            (
                timezone.timedelta(minutes=10),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 10)
                % {"minutes": 10},
            ),
            (
                timezone.timedelta(minutes=15),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 15)
                % {"minutes": 15},
            ),
            (
                timezone.timedelta(minutes=30),
                ngettext_lazy("%(minutes)d minute", "%(minutes)d minutes", 30)
                % {"minutes": 30},
            ),
        ],
    )
    dashboard_hide_empty = models.BooleanField(
        verbose_name=_("Hide Empty Dashboard Cards"), default=False, editable=True
    )
    dashboard_hide_age = models.DurationField(
        verbose_name=_("Hide data older than"),
        help_text=_(
            "This setting controls which data will be shown " "in the dashboard."
        ),
        blank=True,
        null=True,
        default=None,
        choices=[
            (None, _("show all data")),
            (
                timezone.timedelta(days=1),
                ngettext_lazy("%(days)d day", "%(days)d days", 1) % {"days": 1},
            ),
            (
                timezone.timedelta(days=2),
                ngettext_lazy("%(days)d day", "%(days)d days", 2) % {"days": 2},
            ),
            (
                timezone.timedelta(days=3),
                ngettext_lazy("%(days)d day", "%(days)d days", 3) % {"days": 3},
            ),
            (
                timezone.timedelta(weeks=1),
                ngettext_lazy("%(weeks)d week", "%(weeks)d weeks", 1) % {"weeks": 1},
            ),
            (
                timezone.timedelta(weeks=4),
                ngettext_lazy("%(weeks)d week", "%(weeks)d weeks", 4) % {"weeks": 4},
            ),
        ],
    )
    language = models.CharField(
        choices=settings.LANGUAGES,
        default=settings.LANGUAGE_CODE,
        max_length=255,
        verbose_name=_("Language"),
    )
    timezone = models.CharField(
        choices=sorted(
            tuple(zip(zoneinfo.available_timezones(), zoneinfo.available_timezones()))
        ),
        default=timezone.get_default_timezone_name(),
        max_length=100,
        verbose_name=_("Timezone"),
    )
    pagination_count = models.PositiveIntegerField(
        choices=[
            (10, _("%(count)d Per Page") % {"count": 10}),
            (25, _("%(count)d Per Page") % {"count": 25}),
            (50, _("%(count)d Per Page") % {"count": 50}),
            (100, _("%(count)d Per Page") % {"count": 100}),
            (250, _("%(count)d Per Page") % {"count": 250}),
            (0, _("Show All")),
        ],
        default=25,
        verbose_name=_("Items Per Page"),
    )
    access_expires = models.DateTimeField(
        blank=True,
        null=True,
        help_text=_(
            "Optional. After this time the user can no longer sign in or use "
            "the API."
        ),
        verbose_name=_("Access expires"),
    )

    def __str__(self):
        return str(format_lazy(_("{user}'s Settings"), user=self.user))

    def api_key(self, reset=False):
        """
        Get or create an API key for the associated user.
        :param reset: If True, delete the existing key and create a new one.
        :return: The user's API key.
        """
        if reset:
            Token.objects.get(user=self.user).delete()
        return Token.objects.get_or_create(user=self.user)[0]

    @property
    def access_expired(self):
        return self.access_expires is not None and self.access_expires <= timezone.now()

    @property
    def dashboard_refresh_rate_milliseconds(self):
        """
        Convert seconds to milliseconds to be used in a Javascript setInterval
        function call.
        :return: the refresh rate in milliseconds or None.
        """
        if self.dashboard_refresh_rate:
            return self.dashboard_refresh_rate.seconds * 1000
        return None


class Household(models.Model):
    """
    A family: the tenant that owns children, entries, tags, timers and
    webhook endpoints. Nothing recorded for one household is visible to another.

    The settings that used to be site-wide (when a sleep counts as a nap, how
    time between feedings is measured) are per household, because two families
    on the same installation do not share a routine.
    """

    name = models.CharField(max_length=255, verbose_name=_("Name"))
    created = models.DateTimeField(auto_now_add=True, verbose_name=_("Created"))
    nap_start_min = models.TimeField(
        default=datetime.time(6),
        verbose_name=_("Default minimum nap start time"),
        help_text=_(
            "The minimum default time that a sleep entry is consider a nap. If "
            "set the nap property will be preselected if the start time is "
            "within the bounds."
        ),
    )
    nap_start_max = models.TimeField(
        default=datetime.time(18),
        verbose_name=_("Default maximum nap start time"),
        help_text=_(
            "The maximum default time that a sleep entry is consider a nap. If "
            "set the nap property will be preselected if the start time is "
            "within the bounds."
        ),
    )
    feeding_diff_end = models.BooleanField(
        default=False,
        verbose_name=_("Time diff between feedings based on end"),
        help_text=_(
            "Use feeding end instead of start time for displaying time between "
            "feedings"
        ),
    )

    class Meta:
        ordering = ["name", "id"]
        verbose_name = _("Household")
        verbose_name_plural = _("Households")

    def __str__(self):
        return self.name

    def clean(self):
        from django.core.exceptions import ValidationError

        if (
            self.nap_start_min is not None
            and self.nap_start_max is not None
            and self.nap_start_min > self.nap_start_max
        ):
            raise ValidationError(
                {
                    "nap_start_max": _(
                        "Nap start max. value %(max)s must be greater than nap "
                        "start min. value %(min)s."
                    )
                    % {"max": self.nap_start_max, "min": self.nap_start_min}
                }
            )


class Membership(models.Model):
    """
    A user's place in a household, and what they may do there.

    A user can belong to several households (a grandparent or a nanny looking
    after more than one family) and has a role in each.
    """

    OWNER = "owner"
    CAREGIVER = "caregiver"
    READ_ONLY = "read_only"
    ROLES = [
        (OWNER, _("Owner")),
        (CAREGIVER, _("Caregiver")),
        (READ_ONLY, _("Read-only")),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memberships",
        verbose_name=_("User"),
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        related_name="memberships",
        verbose_name=_("Household"),
    )
    role = models.CharField(
        choices=ROLES, default=CAREGIVER, max_length=20, verbose_name=_("Role")
    )
    created = models.DateTimeField(auto_now_add=True, verbose_name=_("Created"))

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "household"], name="unique_membership"
            )
        ]
        ordering = ["household", "user"]
        verbose_name = _("Membership")
        verbose_name_plural = _("Memberships")

    def __str__(self):
        return "{} / {} ({})".format(self.user, self.household, self.role)

    @property
    def is_owner(self):
        return self.role == self.OWNER

    @property
    def can_write(self):
        """A read-only member can look at the household's data, not change it."""
        return self.role != self.READ_ONLY

    def allows(self, permission):
        """
        Check a Django permission name such as ``core.add_feeding`` against the
        role. This is an additional gate: the user's own permissions still
        have to allow it.
        """
        if self.can_write:
            return True
        return permission.rpartition(".")[2].startswith("view_")


def hash_secret(value):
    """The one-way form in which tokens and codes are stored."""
    return hashlib.sha256(value.encode()).hexdigest()


class Invitation(models.Model):
    """
    An owner's invitation for someone to join their household.

    The link in the email carries a random token; only its hash is stored, so a
    copy of the database cannot be used to accept an invitation. Whoever holds
    the link has seen the email, which is also what proves the address belongs
    to them.
    """

    LIFETIME = datetime.timedelta(days=7)

    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        related_name="invitations",
        verbose_name=_("Household"),
    )
    email = models.EmailField(verbose_name=_("Email"))
    role = models.CharField(
        choices=Membership.ROLES,
        default=Membership.CAREGIVER,
        max_length=20,
        verbose_name=_("Role"),
    )
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created = models.DateTimeField(auto_now_add=True, verbose_name=_("Created"))
    expires = models.DateTimeField(verbose_name=_("Expires"))
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # At most one open invitation per address and household; inviting
            # again sends a fresh link instead.
            models.UniqueConstraint(
                Lower("email"),
                "household",
                condition=models.Q(accepted_at__isnull=True, revoked_at__isnull=True),
                name="unique_open_invitation",
            )
        ]
        ordering = ["-created"]
        verbose_name = _("Invitation")
        verbose_name_plural = _("Invitations")

    def __str__(self):
        return "{} -> {} ({})".format(self.email, self.household, self.role)

    @property
    def is_open(self):
        return self.accepted_at is None and self.revoked_at is None

    @property
    def is_usable(self):
        return self.is_open and self.expires > timezone.now()

    def new_token(self):
        """Replace the link: returns the new token, which is not stored."""
        token = secrets.token_urlsafe(32)
        self.token_hash = hash_secret(token)
        self.expires = timezone.now() + self.LIFETIME
        return token

    @classmethod
    def by_token(cls, token):
        try:
            return cls.objects.select_related("household").get(
                token_hash=hash_secret(token or "")
            )
        except cls.DoesNotExist:
            return None


class ApiToken(models.Model):
    """
    A named API key a user made for an application, listed and revoked on the
    user's tokens page. Only a hash of the key is stored: it is shown once, when
    it is made.
    """

    PREFIX = "nst_"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="api_tokens",
        verbose_name=_("User"),
    )
    name = models.CharField(max_length=100, verbose_name=_("Name"))
    key_hash = models.CharField(max_length=64, unique=True, editable=False)
    hint = models.CharField(max_length=16, editable=False)
    created = models.DateTimeField(auto_now_add=True, verbose_name=_("Created"))
    last_used = models.DateTimeField(null=True, blank=True, verbose_name=_("Last used"))

    class Meta:
        ordering = ["-created"]
        verbose_name = _("API token")
        verbose_name_plural = _("API tokens")

    def __str__(self):
        return "{} ({}...)".format(self.name, self.hint)

    @classmethod
    def issue(cls, user, name):
        """Make a token. Returns it and the key, which is not stored."""
        key = cls.PREFIX + secrets.token_urlsafe(32)
        token = cls.objects.create(
            user=user,
            name=name,
            key_hash=hash_secret(key),
            hint=key[: len(cls.PREFIX) + 4],
        )
        return token, key

    @classmethod
    def by_key(cls, key):
        if not key.startswith(cls.PREFIX):
            return None
        try:
            return cls.objects.select_related("user").get(key_hash=hash_secret(key))
        except cls.DoesNotExist:
            return None


class TotpDevice(models.Model):
    """The authenticator app a user signs in with, as a second factor."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="totp_device",
    )
    secret = models.CharField(max_length=64, editable=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    # The last time step accepted, so a code cannot be used twice.
    last_counter = models.BigIntegerField(default=0, editable=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Authenticator")
        verbose_name_plural = _("Authenticators")

    def __str__(self):
        return str(self.user)

    @property
    def is_confirmed(self):
        return self.confirmed_at is not None


class RecoveryCode(models.Model):
    """A single-use code that replaces an authenticator code, for a lost phone."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recovery_codes",
    )
    code_hash = models.CharField(max_length=64, editable=False)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "code_hash"], name="nesture_rec_user_code_idx")
        ]

    @classmethod
    def issue(cls, user, count=8):
        """Replace the user's codes with new ones. Returns the codes to show."""
        cls.objects.filter(user=user).delete()
        codes = [
            "-".join(
                (secrets.token_hex(2) + secrets.token_hex(2))[i : i + 4] for i in (0, 4)
            )
            for _ in range(count)
        ]
        cls.objects.bulk_create(
            [cls(user=user, code_hash=hash_secret(code)) for code in codes]
        )
        return codes

    @classmethod
    def consume(cls, user, code):
        """Use a code. True if it was one of the user's unused codes."""
        code = (code or "").strip().lower().replace(" ", "")
        updated = cls.objects.filter(
            user=user, code_hash=hash_secret(code), used_at__isnull=True
        ).update(used_at=timezone.now())
        return updated == 1


def access_expired(user):
    """
    Check if a user's access has expired.
    :param user: The user to check.
    :return: True if the user has an access expiry time that has passed.
    """
    try:
        return user.settings.access_expired
    except Settings.DoesNotExist:
        return False


@receiver(post_save, sender=get_user_model())
def create_user_settings(sender, instance, created, **kwargs):
    if created:
        Settings.objects.create(user=instance)


@receiver(post_save, sender=get_user_model())
def save_user_settings(sender, instance, **kwargs):
    instance.settings.save()
