# -*- coding: utf-8 -*-
from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from nesture.models import Household, Membership

User = get_user_model()

NAME_LENGTH = User._meta.get_field("first_name").max_length
EMAIL_LENGTH = User._meta.get_field("username").max_length


def email_taken(email, exclude=None):
    """Whether an account already uses this address (any capitalization)."""
    users = User.objects.filter(email__iexact=email)
    if exclude is not None:
        users = users.exclude(pk=exclude.pk)
    return users.exists()


def create_user(email, name, password):
    """
    Make an active account whose username is its email address (or, if some
    other account already has that username, the address with a number).
    """
    email = email.strip().lower()
    username = email
    number = 1
    while User.objects.filter(username__iexact=username).exists():
        number += 1
        username = f"{email[: EMAIL_LENGTH - 6]}-{number}"
    return User.objects.create_user(
        username=username, email=email, password=password, first_name=name
    )


class EmailAuthenticationForm(AuthenticationForm):
    """Log in with the username or the email address."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = _("Email or username")
        self.fields["username"].max_length = 254

    def clean(self):
        username = self.cleaned_data.get("username")
        if username and "@" in username:
            # Axes counts failures by username, so use the username throughout.
            matches = list(User.objects.filter(email__iexact=username.strip())[:2])
            if len(matches) == 1:
                self.cleaned_data["username"] = matches[0].get_username()
        return super().clean()


class PasswordFields(forms.Form):
    password1 = forms.CharField(
        label=_("Password"), strip=False, widget=forms.PasswordInput
    )
    password2 = forms.CharField(
        label=_("Password confirmation"), strip=False, widget=forms.PasswordInput
    )

    def password_user(self):
        """A user to compare the password with (similarity validation)."""
        return None

    def clean(self):
        cleaned = super().clean()
        one, two = cleaned.get("password1"), cleaned.get("password2")
        if one and two:
            if one != two:
                self.add_error("password2", _("The two password fields didn't match."))
            else:
                try:
                    validate_password(one, self.password_user())
                except ValidationError as error:
                    self.add_error("password1", error)
        return cleaned


class SignUpForm(forms.Form):
    name = forms.CharField(label=_("Your name"), max_length=NAME_LENGTH)
    email = forms.EmailField(label=_("Email"), max_length=EMAIL_LENGTH)
    household_name = forms.CharField(
        label=_("Household name"),
        max_length=Household._meta.get_field("name").max_length,
        help_text=_("For example, the family name."),
    )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class SignUpPasswordForm(PasswordFields):
    """The last step of signing up, on the page the emailed link opens."""

    def __init__(self, *args, email, name, **kwargs):
        super().__init__(*args, **kwargs)
        self.email, self.name = email, name

    def password_user(self):
        return User(username=self.email, email=self.email, first_name=self.name)


class AcceptInvitationForm(PasswordFields):
    """For someone with no account yet, accepting an invitation."""

    name = forms.CharField(label=_("Your name"), max_length=NAME_LENGTH)
    field_order = ["name", "password1", "password2"]

    def __init__(self, *args, email, **kwargs):
        super().__init__(*args, **kwargs)
        self.email = email

    def password_user(self):
        return User(username=self.email, email=self.email)


class InviteForm(forms.Form):
    email = forms.EmailField(label=_("Email"), max_length=254)
    role = forms.ChoiceField(
        label=_("Role"),
        choices=Membership.ROLES,
        initial=Membership.CAREGIVER,
        help_text=_(
            "Owners manage the household and its members. Caregivers add and "
            "change entries. Read-only members can only look."
        ),
    )

    def __init__(self, *args, household, **kwargs):
        super().__init__(*args, **kwargs)
        self.household = household

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Membership.objects.filter(
            household=self.household, user__email__iexact=email
        ).exists():
            raise ValidationError(_("This person is already a member."))
        return email


class RoleForm(forms.Form):
    role = forms.ChoiceField(choices=Membership.ROLES)


class PasswordConfirmForm(forms.Form):
    """Asks for the current password before something that is hard to undo."""

    password = forms.CharField(
        label=_("Current password"), strip=False, widget=forms.PasswordInput
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise ValidationError(_("The password is not correct."))
        return password


class EmailChangeForm(PasswordConfirmForm):
    email = forms.EmailField(label=_("New email"), max_length=EMAIL_LENGTH)
    field_order = ["email", "password"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email == (self.user.email or "").lower():
            raise ValidationError(_("This is already your email address."))
        if email_taken(email, exclude=self.user):
            raise ValidationError(_("This email address is already in use."))
        return email


class TokenForm(forms.Form):
    name = forms.CharField(
        label=_("Name"),
        max_length=100,
        help_text=_("What the token is for, such as the app that will use it."),
    )


class CodeForm(forms.Form):
    code = forms.CharField(
        label=_("Code"),
        max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code"}),
    )


class PasswordAndCodeForm(PasswordConfirmForm, CodeForm):
    field_order = ["password", "code"]
