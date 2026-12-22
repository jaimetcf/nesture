# -*- coding: utf-8 -*-
"""The emails the account pages send. Plain text, short, with one link each."""

from django.core.mail import send_mail
from django.utils.translation import gettext as _


def send(to, subject, body):
    send_mail(subject, body, None, [to])


def signup_link(to, name, link):
    send(
        to,
        _("Confirm your email address"),
        _(
            "Hello %(name)s,\n\n"
            "To finish creating your Nesture account, open this link and choose "
            "a password:\n\n%(link)s\n\n"
            "The link works for 3 days. If you did not ask for an account, you "
            "can ignore this email."
        )
        % {"name": name, "link": link},
    )


def already_registered(to, link):
    send(
        to,
        _("You already have a Nesture account"),
        _(
            "Someone asked to sign up for Nesture with this address, but it "
            "already has an account.\n\nLog in here:\n\n%(link)s\n\n"
            'If you forgot your password, use "Forgot your password?" on that '
            "page. If this was not you, you can ignore this email."
        )
        % {"link": link},
    )


def invitation(to, inviter, household, role, link):
    send(
        to,
        _("%(inviter)s invited you to %(household)s on Nesture")
        % {"inviter": inviter, "household": household},
        _(
            '%(inviter)s invited you to join the household "%(household)s" '
            "on Nesture as %(role)s.\n\nOpen this link to accept:\n\n%(link)s\n\n"
            "The invitation works for 7 days. If you were not expecting it, "
            "you can ignore this email."
        )
        % {
            "inviter": inviter,
            "household": household,
            "role": role,
            "link": link,
        },
    )


def email_change(to, link):
    send(
        to,
        _("Confirm your new email address"),
        _(
            "Open this link to use this address for your Nesture account:\n\n"
            "%(link)s\n\nThe link works for 1 day. If you did not ask for this, "
            "ignore this email; nothing changes."
        )
        % {"link": link},
    )


def email_changed(to, new):
    send(
        to,
        _("Your Nesture email address was changed"),
        _(
            "The email address of your Nesture account was changed to %(new)s. "
            "If this was not you, reset your password right away."
        )
        % {"new": new},
    )
