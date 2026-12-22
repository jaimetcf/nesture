# -*- coding: utf-8 -*-
from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import post_migrate

from nesture import VERSION


def create_read_only_group(sender, **kwargs):
    from django.contrib.auth.models import Group

    Group.objects.get_or_create(name=settings.NESTURE["READ_ONLY_GROUP_NAME"])
    Group.objects.get_or_create(name=settings.NESTURE["CAREGIVER_GROUP_NAME"])


class NestureConfig(AppConfig):
    name = "nesture"
    verbose_name = "Nesture"
    version = VERSION
    version_string = VERSION

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)

        post_migrate.connect(create_read_only_group, sender=self)
