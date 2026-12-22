# -*- coding: utf-8 -*-
"""
Accounts: signing up, logging in (with a second factor), inviting people to a
household and managing them, changing the email address, deleting the account,
API tokens and two-factor setup.
"""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, views as auth_views
from django.core import signing
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views import View
from django.views.decorators.cache import never_cache
from rest_framework.authtoken.models import Token

from nesture import account_forms as forms
from nesture import mail, ratelimit, totp
from nesture.mixins import (
    HouseholdRequiredMixin,
    LoginRequiredMixin,
    OwnerRequiredMixin,
)
from nesture.models import (
    ApiToken,
    Household,
    Invitation,
    Membership,
    RecoveryCode,
    TotpDevice,
)
from nesture.tenancy import SESSION_KEY

User = get_user_model()

MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"
SIGNUP_SALT = "nesture.signup"
SIGNUP_MAX_AGE = 3 * 24 * 3600
EMAIL_CHANGE_SALT = "nesture.email-change"
EMAIL_CHANGE_MAX_AGE = 24 * 3600
PRE_2FA = "pre_2fa"
PRE_2FA_MAX_AGE = 300


def absolute(request, name, *args):
    return request.build_absolute_uri(reverse(name, args=args))


def safe_next(request, value):
    if value and url_has_allowed_host_and_scheme(
        value, {request.get_host()}, request.is_secure()
    ):
        return value
    return reverse("nesture:root-router")


def start_session(request, user, household=None, backend=MODEL_BACKEND):
    login(request, user, backend=backend)
    if household is not None:
        request.session[SESSION_KEY] = household.pk


def has_two_factor(user):
    device = TotpDevice.objects.filter(user=user).first() if user.pk else None
    return device is not None and device.is_confirmed


def check_second_factor(user, code):
    """Accept an authenticator code (once) or a recovery code."""
    device = TotpDevice.objects.filter(user=user, confirmed_at__isnull=False).first()
    if device is not None:
        counter = totp.verify(device.secret, code, device.last_counter)
        if counter is not None:
            # Atomically, so one code cannot be used twice in parallel.
            used = TotpDevice.objects.filter(
                pk=device.pk, last_counter__lt=counter
            ).update(last_counter=counter)
            if used:
                return True
    return RecoveryCode.consume(user, code)


def refuse_too_many(request, error):
    return ratelimit.too_many(request, error.wait)


def two_factor_limited(request, user):
    """Count a second-factor attempt; a response if the limit is used up."""
    if not ratelimit.hit("two-factor", f"uid:{user.pk}"):
        return ratelimit.too_many(request, settings.RATE_LIMITS["two-factor"][1])
    return None


# --- Signing up -----------------------------------------------------------


class SignUpEnabledMixin:
    def dispatch(self, request, *args, **kwargs):
        if not settings.SIGNUP_ENABLED:
            raise Http404()
        return super().dispatch(request, *args, **kwargs)


@method_decorator(never_cache, name="dispatch")
class SignUp(SignUpEnabledMixin, View):
    """
    Step one: name, email and household name. Nothing is created yet; a link
    is emailed, and the account is made when it is opened and a password is
    chosen. This way nobody can register an address they do not own.
    """

    template_name = "accounts/signup.html"

    def get(self, request):
        return render(request, self.template_name, {"form": forms.SignUpForm()})

    def post(self, request):
        form = forms.SignUpForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        data = form.cleaned_data
        try:
            ratelimit.check(request, "signup", data["email"])
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        if forms.email_taken(data["email"]):
            # Say nothing different on screen, so the form cannot be used to
            # find out who has an account.
            mail.already_registered(data["email"], absolute(request, "nesture:login"))
        else:
            token = signing.dumps(
                {
                    "email": data["email"],
                    "name": data["name"],
                    "household": data["household_name"],
                },
                salt=SIGNUP_SALT,
            )
            mail.signup_link(
                data["email"],
                data["name"],
                absolute(request, "nesture:signup-verify", token),
            )
        request.session["signup_email"] = data["email"]
        return redirect("nesture:signup-sent")


class SignUpSent(SignUpEnabledMixin, View):
    def get(self, request):
        return render(
            request,
            "accounts/signup_sent.html",
            {"email": request.session.get("signup_email", "")},
        )


@method_decorator(never_cache, name="dispatch")
class SignUpVerify(SignUpEnabledMixin, View):
    """Step two: the emailed link. Choose a password; the account is made."""

    template_name = "accounts/signup_verify.html"

    def load(self, token):
        try:
            return signing.loads(token, salt=SIGNUP_SALT, max_age=SIGNUP_MAX_AGE)
        except signing.BadSignature:
            return None

    def get(self, request, token):
        data = self.load(token)
        if data is None:
            return render(request, "accounts/signup_invalid.html", status=400)
        form = forms.SignUpPasswordForm(email=data["email"], name=data["name"])
        return render(request, self.template_name, {"form": form, "data": data})

    def post(self, request, token):
        try:
            ratelimit.check(request, "verify")
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        data = self.load(token)
        if data is None:
            return render(request, "accounts/signup_invalid.html", status=400)
        form = forms.SignUpPasswordForm(
            request.POST, email=data["email"], name=data["name"]
        )
        if not form.is_valid():
            return render(request, self.template_name, {"form": form, "data": data})
        if forms.email_taken(data["email"]):
            # The link was already used (or the address registered since).
            messages.info(request, _("This address already has an account."))
            return redirect("nesture:login")
        try:
            with transaction.atomic():
                user = forms.create_user(
                    data["email"], data["name"], form.cleaned_data["password1"]
                )
                household = Household.objects.create(name=data["household"])
                Membership.objects.create(
                    user=user, household=household, role=Membership.OWNER
                )
        except IntegrityError:
            messages.info(request, _("This address already has an account."))
            return redirect("nesture:login")
        start_session(request, user, household)
        return redirect("nesture:root-router")


# --- Logging in -----------------------------------------------------------


class LoginView(auth_views.LoginView):
    """
    The login page. With a second factor set up, a correct password leads to
    the code page instead of straight in.
    """

    form_class = forms.EmailAuthenticationForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["signup_enabled"] = settings.SIGNUP_ENABLED
        return context

    def form_valid(self, form):
        user = form.get_user()
        if not has_two_factor(user):
            return super().form_valid(form)
        self.request.session[PRE_2FA] = {
            "uid": user.pk,
            "backend": user.backend,
            "next": self.get_redirect_url(),
            "at": timezone.now().timestamp(),
        }
        return redirect("nesture:login-verify")


@method_decorator(never_cache, name="dispatch")
class LoginVerify(View):
    """The second step of logging in: an authenticator or recovery code."""

    template_name = "accounts/login_verify.html"

    def pending(self, request):
        data = request.session.get(PRE_2FA)
        if not data or timezone.now().timestamp() - data["at"] > PRE_2FA_MAX_AGE:
            request.session.pop(PRE_2FA, None)
            return None, None
        user = User.objects.filter(pk=data["uid"], is_active=True).first()
        return data, user

    def get(self, request):
        data, user = self.pending(request)
        if user is None:
            return redirect("nesture:login")
        return render(request, self.template_name, {"form": forms.CodeForm()})

    def post(self, request):
        data, user = self.pending(request)
        if user is None:
            return redirect("nesture:login")
        limited = two_factor_limited(request, user)
        if limited is not None:
            request.session.pop(PRE_2FA, None)
            return limited
        form = forms.CodeForm(request.POST)
        if form.is_valid() and check_second_factor(user, form.cleaned_data["code"]):
            ratelimit.reset("two-factor", f"uid:{user.pk}")
            request.session.pop(PRE_2FA, None)
            login(request, user, backend=data["backend"])
            return HttpResponseRedirect(safe_next(request, data["next"]))
        form.add_error("code", _("The code is not correct."))
        return render(request, self.template_name, {"form": form})


class AdminLogin(View):
    """The admin has no second step, so it logs in on the normal page."""

    def get(self, request):
        return redirect(
            "{}?next={}".format(reverse("nesture:login"), reverse("admin:index"))
        )

    post = get


class PasswordResetView(auth_views.PasswordResetView):
    success_url = reverse_lazy("nesture:password_reset_done")

    def form_valid(self, form):
        try:
            ratelimit.check(self.request, "password-reset", form.cleaned_data["email"])
        except ratelimit.RateLimited as error:
            return refuse_too_many(self.request, error)
        return super().form_valid(form)


# --- Household members ----------------------------------------------------


class MemberBase(LoginRequiredMixin, HouseholdRequiredMixin, OwnerRequiredMixin, View):
    def memberships(self):
        return self.request.household.memberships.select_related("user")

    def other_owner_exists(self, membership):
        return (
            self.request.household.memberships.filter(role=Membership.OWNER)
            .exclude(pk=membership.pk)
            .exists()
        )


class Members(MemberBase):
    """The household's members and open invitations, and a form to invite."""

    template_name = "accounts/members.html"

    def render_page(self, request, form):
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "members": self.memberships(),
                "invitations": request.household.invitations.filter(
                    accepted_at__isnull=True, revoked_at__isnull=True
                ),
                "roles": Membership.ROLES,
            },
        )

    def get(self, request):
        return self.render_page(request, forms.InviteForm(household=request.household))

    def post(self, request):
        form = forms.InviteForm(request.POST, household=request.household)
        if not form.is_valid():
            return self.render_page(request, form)
        try:
            ratelimit.check(request, "invite", f"user:{request.user.pk}")
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        invitation, _created = Invitation.objects.get_or_create(
            household=request.household,
            email=form.cleaned_data["email"],
            accepted_at=None,
            revoked_at=None,
            defaults={
                "role": form.cleaned_data["role"],
                "invited_by": request.user,
                "expires": timezone.now(),
            },
        )
        invitation.role = form.cleaned_data["role"]
        invitation.invited_by = request.user
        send_invitation(request, invitation)
        messages.success(
            request, _("Invitation sent to %(email)s.") % {"email": invitation.email}
        )
        return redirect("nesture:members")


def send_invitation(request, invitation):
    """Give the invitation a new link and email it."""
    token = invitation.new_token()
    invitation.save()
    mail.invitation(
        invitation.email,
        request.user.get_full_name() or request.user.get_username(),
        invitation.household.name,
        invitation.get_role_display(),
        absolute(request, "nesture:invitation-accept", token),
    )


class InvitationResend(MemberBase):
    http_method_names = ["post"]

    def post(self, request, pk):
        invitation = get_object_or_404(
            request.household.invitations, pk=pk, accepted_at=None, revoked_at=None
        )
        try:
            ratelimit.check(request, "invite", f"user:{request.user.pk}")
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        send_invitation(request, invitation)
        messages.success(request, _("Invitation sent again."))
        return redirect("nesture:members")


class InvitationRevoke(MemberBase):
    http_method_names = ["post"]

    def post(self, request, pk):
        invitation = get_object_or_404(
            request.household.invitations, pk=pk, accepted_at=None, revoked_at=None
        )
        invitation.revoked_at = timezone.now()
        invitation.save(update_fields=["revoked_at"])
        messages.success(request, _("Invitation withdrawn."))
        return redirect("nesture:members")


class MemberRole(MemberBase):
    http_method_names = ["post"]

    def post(self, request, pk):
        membership = get_object_or_404(self.memberships(), pk=pk)
        form = forms.RoleForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Choose a role."))
        elif (
            form.cleaned_data["role"] != Membership.OWNER
            and membership.is_owner
            and not self.other_owner_exists(membership)
        ):
            messages.error(request, _("A household needs at least one owner."))
        else:
            membership.role = form.cleaned_data["role"]
            membership.save(update_fields=["role"])
            messages.success(request, _("Role updated."))
        return redirect("nesture:members")


class MemberRemove(MemberBase):
    http_method_names = ["post"]

    def post(self, request, pk):
        membership = get_object_or_404(self.memberships(), pk=pk)
        if membership.is_owner and not self.other_owner_exists(membership):
            messages.error(request, _("A household needs at least one owner."))
        else:
            membership.delete()
            messages.success(request, _("Member removed."))
        return redirect("nesture:members")


class HouseholdLeave(LoginRequiredMixin, HouseholdRequiredMixin, View):
    """A member leaves the active household. The last owner cannot."""

    http_method_names = ["post"]

    def post(self, request):
        membership = request.membership
        others = request.household.memberships.exclude(pk=membership.pk)
        if membership.is_owner and not others.filter(role=Membership.OWNER).exists():
            messages.error(
                request,
                _(
                    "You are the only owner. Make someone else an owner first, "
                    "or delete your account to delete the household."
                ),
            )
            return redirect("nesture:root-router")
        membership.delete()
        request.session.pop(SESSION_KEY, None)
        messages.success(request, _("You left the household."))
        return redirect("nesture:root-router")


@method_decorator(never_cache, name="dispatch")
class InvitationAccept(View):
    """
    The invitation link. The link proves the invited address is the visitor's,
    so a person with no account can make one here; someone with an account
    must be logged in to it.
    """

    template_name = "accounts/invitation_accept.html"

    def get_invitation(self, token):
        invitation = Invitation.by_token(token)
        return invitation if invitation is not None and invitation.is_usable else None

    def invalid(self, request):
        return render(request, "accounts/invitation_invalid.html", status=400)

    def join(self, invitation, user):
        with transaction.atomic():
            invitation = Invitation.objects.select_for_update().get(pk=invitation.pk)
            if not invitation.is_usable:
                return False
            Membership.objects.get_or_create(
                user=user,
                household=invitation.household,
                defaults={"role": invitation.role},
            )
            invitation.accepted_at = timezone.now()
            invitation.accepted_by = user
            invitation.save(update_fields=["accepted_at", "accepted_by"])
        return True

    def to_login(self, token):
        return redirect(
            "{}?next={}".format(
                reverse("nesture:login"),
                reverse("nesture:invitation-accept", args=[token]),
            )
        )

    def get(self, request, token):
        invitation = self.get_invitation(token)
        if invitation is None:
            return self.invalid(request)
        context = {"invitation": invitation}
        if request.user.is_authenticated:
            context["matches"] = request.user.email.lower() == invitation.email.lower()
        elif forms.email_taken(invitation.email):
            return self.to_login(token)
        else:
            context["form"] = forms.AcceptInvitationForm(email=invitation.email)
        return render(request, self.template_name, context)

    def post(self, request, token):
        try:
            ratelimit.check(request, "invite-accept")
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        invitation = self.get_invitation(token)
        if invitation is None:
            return self.invalid(request)
        context = {"invitation": invitation}
        if request.user.is_authenticated:
            if request.user.email.lower() != invitation.email.lower():
                context["matches"] = False
                return render(request, self.template_name, context, status=403)
            user = request.user
        elif forms.email_taken(invitation.email):
            return self.to_login(token)
        else:
            form = forms.AcceptInvitationForm(request.POST, email=invitation.email)
            if not form.is_valid():
                context["form"] = form
                return render(request, self.template_name, context)
            try:
                with transaction.atomic():
                    user = forms.create_user(
                        invitation.email,
                        form.cleaned_data["name"],
                        form.cleaned_data["password1"],
                    )
            except IntegrityError:
                return self.to_login(token)
        if not self.join(invitation, user):
            return self.invalid(request)
        if request.user.is_authenticated:
            request.session[SESSION_KEY] = invitation.household.pk
        else:
            start_session(request, user, invitation.household)
        messages.success(
            request,
            _("You joined %(household)s.") % {"household": invitation.household.name},
        )
        return redirect("nesture:root-router")


# --- Email address and account ---------------------------------------------


@method_decorator(never_cache, name="dispatch")
class EmailChange(LoginRequiredMixin, View):
    """Ask to use another address; a link to the new address confirms it."""

    template_name = "accounts/email_change.html"

    def get(self, request):
        form = forms.EmailChangeForm(user=request.user)
        return render(request, self.template_name, {"form": form})

    def post(self, request):
        form = forms.EmailChangeForm(request.POST, user=request.user)
        try:
            ratelimit.check(request, "email-change", f"user:{request.user.pk}")
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        token = signing.dumps(
            {
                "uid": request.user.pk,
                "old": request.user.email,
                "new": form.cleaned_data["email"],
            },
            salt=EMAIL_CHANGE_SALT,
        )
        mail.email_change(
            form.cleaned_data["email"],
            absolute(request, "nesture:email-change-confirm", token),
        )
        messages.success(
            request,
            _("We sent a link to %(email)s. Open it to finish the change.")
            % {"email": form.cleaned_data["email"]},
        )
        return redirect("nesture:email-change")


@method_decorator(never_cache, name="dispatch")
class EmailChangeConfirm(LoginRequiredMixin, View):
    template_name = "accounts/email_change_confirm.html"

    def load(self, request, token):
        try:
            data = signing.loads(
                token, salt=EMAIL_CHANGE_SALT, max_age=EMAIL_CHANGE_MAX_AGE
            )
        except signing.BadSignature:
            return None
        if data["uid"] != request.user.pk or request.user.email != data["old"]:
            return None
        return data

    def get(self, request, token):
        data = self.load(request, token)
        if data is None:
            return render(request, "accounts/email_change_invalid.html", status=400)
        return render(request, self.template_name, {"new": data["new"]})

    def post(self, request, token):
        data = self.load(request, token)
        if data is None:
            return render(request, "accounts/email_change_invalid.html", status=400)
        user = request.user
        if forms.email_taken(data["new"], exclude=user):
            messages.error(request, _("This email address is already in use."))
            return redirect("nesture:email-change")
        with transaction.atomic():
            if user.username.lower() == (data["old"] or "").lower():
                if not User.objects.filter(username__iexact=data["new"]).exists():
                    user.username = data["new"]
            user.email = data["new"]
            user.save(update_fields=["username", "email"])
        if data["old"]:
            mail.email_changed(data["old"], data["new"])
        messages.success(request, _("Your email address was changed."))
        return redirect("nesture:email-change")


@method_decorator(never_cache, name="dispatch")
class AccountDelete(LoginRequiredMixin, View):
    """
    Delete the account. Households where this user was the only member go with
    it; a household with other members keeps going, so one of them must be made
    owner first.
    """

    template_name = "accounts/account_delete.html"

    def blocking(self, user):
        """Households the user owns alone but others still belong to."""
        blocked = []
        owned = user.memberships.filter(role=Membership.OWNER)
        for membership in owned.select_related("household"):
            household = membership.household
            others = household.memberships.exclude(user=user)
            if others.exists() and not others.filter(role=Membership.OWNER).exists():
                blocked.append(household)
        return blocked

    def context(self, request, form):
        return {
            "form": form,
            "blocked": self.blocking(request.user),
            "protected": request.user.is_staff or request.user.is_superuser,
        }

    def get(self, request):
        form = forms.PasswordConfirmForm(user=request.user)
        return render(request, self.template_name, self.context(request, form))

    def post(self, request):
        user = request.user
        try:
            ratelimit.check(request, "account-delete", f"user:{user.pk}")
        except ratelimit.RateLimited as error:
            return refuse_too_many(request, error)
        form = forms.PasswordConfirmForm(request.POST, user=user)
        context = self.context(request, form)
        if context["blocked"] or context["protected"] or not form.is_valid():
            return render(request, self.template_name, context)
        with transaction.atomic():
            for membership in user.memberships.select_related("household"):
                household = membership.household
                if not household.memberships.exclude(user=user).exists():
                    household.delete()
            logout(request)
            user.delete()
        return redirect("nesture:login")


# --- API tokens -----------------------------------------------------------


@method_decorator(never_cache, name="dispatch")
class ApiTokens(LoginRequiredMixin, View):
    template_name = "accounts/tokens.html"

    def context(self, request, form, new_key=None):
        return {
            "form": form,
            "tokens": request.user.api_tokens.all(),
            "legacy": Token.objects.filter(user=request.user).first(),
            "new_key": new_key,
        }

    def get(self, request):
        context = self.context(request, forms.TokenForm())
        return render(request, self.template_name, context)

    def post(self, request):
        form = forms.TokenForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, self.context(request, form))
        _token, key = ApiToken.issue(request.user, form.cleaned_data["name"])
        # The key is shown now and never again.
        context = self.context(request, forms.TokenForm(), new_key=key)
        return render(request, self.template_name, context)


class ApiTokenRevoke(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk=None):
        if pk is None:
            Token.objects.filter(user=request.user).delete()
        else:
            get_object_or_404(request.user.api_tokens, pk=pk).delete()
        messages.success(request, _("Token revoked."))
        return redirect("nesture:tokens")


# --- Two-factor ------------------------------------------------------------


def two_factor_required(user):
    return settings.REQUIRE_2FA_FOR_STAFF and (user.is_staff or user.is_superuser)


@method_decorator(never_cache, name="dispatch")
class TwoFactor(LoginRequiredMixin, View):
    """Status, and the places to turn it on, off or get new recovery codes."""

    template_name = "accounts/two_factor.html"

    def get(self, request):
        return render(
            request,
            self.template_name,
            {
                "enabled": has_two_factor(request.user),
                "required": two_factor_required(request.user),
                "form": forms.PasswordAndCodeForm(user=request.user),
            },
        )


@method_decorator(never_cache, name="dispatch")
class TwoFactorSetup(LoginRequiredMixin, View):
    template_name = "accounts/two_factor_setup.html"

    def device(self, user):
        device, _created = TotpDevice.objects.get_or_create(
            user=user, defaults={"secret": totp.generate_secret()}
        )
        return device

    def context(self, request, device, form):
        account = request.user.email or request.user.get_username()
        return {
            "form": form,
            "secret": device.secret,
            "uri": totp.provisioning_uri(account, device.secret),
        }

    def get(self, request):
        if has_two_factor(request.user):
            return redirect("nesture:two-factor")
        device = self.device(request.user)
        context = self.context(request, device, forms.CodeForm())
        return render(request, self.template_name, context)

    def post(self, request):
        if has_two_factor(request.user):
            return redirect("nesture:two-factor")
        device = self.device(request.user)
        form = forms.CodeForm(request.POST)
        limited = two_factor_limited(request, request.user)
        if limited is not None:
            return limited
        if form.is_valid():
            counter = totp.verify(device.secret, form.cleaned_data["code"])
            if counter is not None:
                device.confirmed_at = timezone.now()
                device.last_counter = counter
                device.save(update_fields=["confirmed_at", "last_counter"])
                codes = RecoveryCode.issue(request.user)
                return render(request, "accounts/recovery_codes.html", {"codes": codes})
            form.add_error("code", _("The code is not correct."))
        context = self.context(request, device, form)
        return render(request, self.template_name, context)


class TwoFactorChange(LoginRequiredMixin, View):
    """Turn two-factor off, or replace the recovery codes (password and code)."""

    http_method_names = ["post"]
    regenerate = False

    def post(self, request):
        user = request.user
        form = forms.PasswordAndCodeForm(request.POST, user=user)
        limited = two_factor_limited(request, user)
        if limited is not None:
            return limited
        if not has_two_factor(user):
            return redirect("nesture:two-factor")
        if not self.regenerate and two_factor_required(user):
            messages.error(
                request, _("Two-factor login is required for staff accounts.")
            )
            return redirect("nesture:two-factor")
        if not form.is_valid() or not check_second_factor(
            user, form.cleaned_data["code"]
        ):
            messages.error(request, _("The password or the code is not correct."))
            return redirect("nesture:two-factor")
        if self.regenerate:
            codes = RecoveryCode.issue(user)
            return render(request, "accounts/recovery_codes.html", {"codes": codes})
        TotpDevice.objects.filter(user=user).delete()
        RecoveryCode.objects.filter(user=user).delete()
        messages.success(request, _("Two-factor login is off."))
        return redirect("nesture:two-factor")
