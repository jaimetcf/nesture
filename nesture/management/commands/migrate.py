# -*- coding: utf-8 -*-
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.commands import migrate

from nesture.models import Household, Membership


class Command(migrate.Command):
    help = "Creates an initial User (admin/admin) for Nesture."

    def handle(self, *args, **kwargs):
        super(Command, self).handle(*args, **kwargs)

        # Never in the hosted product: a published default password is an open
        # door. Create the first account with `manage.py createuser` instead.
        if not settings.CREATE_DEFAULT_ADMIN:
            return

        superusers = get_user_model().objects.filter(is_superuser=True)
        if len(superusers) == 0:
            default_user = get_user_model().objects.create_user(
                "admin", password="admin"
            )
            default_user.is_superuser = True
            default_user.is_staff = True
            default_user.save()
            household = Household.objects.create(name="Admin household")
            Membership.objects.create(
                user=default_user, household=household, role=Membership.OWNER
            )
