# -*- coding: utf-8 -*-
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from rest_framework import mixins, status, viewsets, views
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.schemas.openapi import AutoSchema
from rest_framework.settings import api_settings
from rest_framework.validators import UniqueTogetherValidator

from core import models
from nesture import models as nesture_models
from nesture.models import Membership
from webhooks import models as webhooks_models

from nesture.tenancy import is_household_scoped

from . import serializers, filters


class HouseholdViewSetMixin:
    """
    Restrict a viewset to the active household, and create new rows in it.

    The household is decided by `api.permissions.NestureDjangoModelPermissions`
    before any of this runs, so a request without one never gets this far for
    tenant data. Every viewset of tenant data uses this mixin: it is what keeps
    a list, a lookup by id and an update or delete inside the household.
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        if is_household_scoped(queryset.model):
            household = getattr(self.request, "household", None)
            return queryset.for_household(household)
        return queryset

    def household_kwargs(self):
        """The household to store on a new row, if the model has one directly."""
        model = self.get_queryset().model
        if any(f.name == "household" for f in model._meta.fields):
            return {"household": self.request.household}
        return {}

    def perform_create(self, serializer):
        serializer.save(**self.household_kwargs())


class AppDataSchema(AutoSchema):
    def map_field(self, field):
        # DRF describes every JSONField as an object, which would have a client
        # generated from the schema refuse a list or a string here.
        if field.field_name == "value":
            return {}
        return super().map_field(field)


class AppDataViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    schema = AppDataSchema()
    queryset = models.AppData.objects.all()
    serializer_class = serializers.AppDataSerializer
    filterset_class = filters.AppDataFilter
    ordering_fields = ("app", "key", "updated")
    ordering = ("child", "app", "key")

    def get_view_name(self):
        """
        Gets the view name without changing the case of the model verbose name.
        """
        name = models.AppData._meta.verbose_name
        if self.suffix:
            name += " " + self.suffix
        return name

    def perform_create(self, serializer):
        self.save_with_conflict_handling(serializer)

    def perform_update(self, serializer):
        self.save_with_conflict_handling(serializer)

    def save_with_conflict_handling(self, serializer):
        instance = serializer.instance
        identity = {
            field: serializer.validated_data.get(field, getattr(instance, field, None))
            for field in ("child", "app", "key")
        }
        # A competing request can claim the key after validation. Use a
        # savepoint so that checking for that conflict remains safe on failure.
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError:
            conflicts = models.AppData.objects.filter(**identity)
            if instance is not None:
                conflicts = conflicts.exclude(pk=instance.pk)
            if not conflicts.exists():
                raise
            message = UniqueTogetherValidator.message.format(
                field_names="child, app, key"
            )
            raise ValidationError(
                {api_settings.NON_FIELD_ERRORS_KEY: [message]}, code="unique"
            )


class BMIViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.BMI.objects.all()
    serializer_class = serializers.BMISerializer
    filterset_fields = ("child", "date")
    ordering_fields = ("child", "date")
    ordering = "-date"

    def get_view_name(self):
        """
        Gets the view name without changing the case of the model verbose name.
        """
        name = models.BMI._meta.verbose_name
        if self.suffix:
            name += " " + self.suffix
        return name


class ChildViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Child.objects.all()
    serializer_class = serializers.ChildSerializer
    lookup_field = "slug"
    filterset_fields = (
        "id",
        "first_name",
        "last_name",
        "slug",
        "birth_date",
        "birth_time",
    )
    ordering_fields = ("birth_date", "birth_time", "first_name", "last_name", "slug")
    ordering = ["-birth_date", "-birth_time"]


class DiaperChangeViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.DiaperChange.objects.all()
    serializer_class = serializers.DiaperChangeSerializer
    filterset_class = filters.DiaperChangeFilter
    ordering_fields = ("amount", "time")
    ordering = "-time"


class FeedingViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Feeding.objects.all()
    serializer_class = serializers.FeedingSerializer
    filterset_class = filters.FeedingFilter
    ordering_fields = ("amount", "duration", "end", "start")
    ordering = "-end"


class HeadCircumferenceViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.HeadCircumference.objects.all()
    serializer_class = serializers.HeadCircumferenceSerializer
    filterset_fields = ("child", "date")
    ordering_fields = ("date", "head_circumference")
    ordering = "-date"


class HeightViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Height.objects.all()
    serializer_class = serializers.HeightSerializer
    filterset_fields = ("child", "date")
    ordering_fields = ("date", "height")
    ordering = "-date"


class MedicationViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Medication.objects.all()
    serializer_class = serializers.MedicationSerializer
    filterset_class = filters.MedicationFilter
    ordering_fields = ("time", "name", "dosage")
    ordering = "-time"

    def get_view_name(self):
        # Use model's verbose_name for consistency with user-facing strings
        name = self.queryset.model._meta.verbose_name
        suffix = getattr(self, "suffix", None)
        if suffix:
            name = f"{name} {suffix}"
        return name


class NoteViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Note.objects.all()
    serializer_class = serializers.NoteSerializer
    filterset_class = filters.NoteFilter
    ordering_fields = "time"
    ordering = "-time"


class PumpingViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Pumping.objects.all()
    serializer_class = serializers.PumpingSerializer
    filterset_class = filters.PumpingFilter
    ordering_fields = ("amount", "duration", "end", "start")
    ordering = "-end"


class SleepViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Sleep.objects.all()
    serializer_class = serializers.SleepSerializer
    filterset_class = filters.SleepFilter
    ordering_fields = ("duration", "end", "start")
    ordering = "-end"


class TagViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Tag.objects.all()
    serializer_class = serializers.TagSerializer
    lookup_field = "slug"
    filterset_fields = ("last_used", "name")
    ordering_fields = ("last_used", "name", "slug")
    ordering = "name"


class TemperatureViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Temperature.objects.all()
    serializer_class = serializers.TemperatureSerializer
    filterset_class = filters.TemperatureFilter
    ordering_fields = ("temperature", "time")
    ordering = "-time"


class TimerViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Timer.objects.all()
    serializer_class = serializers.TimerSerializer
    filterset_class = filters.TimerFilter
    ordering_fields = ("duration", "end", "start")
    ordering = "-start"

    @action(detail=True, methods=["patch"])
    def restart(self, request, pk=None):
        timer = self.get_object()
        timer.restart()
        return Response(self.serializer_class(timer).data)


class TummyTimeViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.TummyTime.objects.all()
    serializer_class = serializers.TummyTimeSerializer
    filterset_class = filters.TummyTimeFilter
    ordering_fields = ("duration", "end", "start")
    ordering = "-start"


class WeightViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = models.Weight.objects.all()
    serializer_class = serializers.WeightSerializer
    filterset_fields = ("child", "date")
    ordering_fields = ("date", "weight")
    ordering = "-date"


class ProfileView(views.APIView):
    schema = AutoSchema(operation_id_base="CurrentProfile")

    action = "get"
    basename = "profile"

    queryset = nesture_models.Settings.objects.all()
    serializer_class = serializers.ProfileSerializer

    def get(self, request):
        settings = get_object_or_404(nesture_models.Settings.objects, user=request.user)
        serializer = self.serializer_class(settings)
        return Response(serializer.data)


class WebhookEndpointViewSet(HouseholdViewSetMixin, viewsets.ModelViewSet):
    queryset = webhooks_models.WebhookEndpoint.objects.all()
    serializer_class = serializers.WebhookEndpointSerializer
    filterset_fields = ("active",)
    ordering_fields = ("name", "created", "last_delivery")
    ordering = "name"

    def create(self, request, *args, **kwargs):
        """
        Create an endpoint and return its secret this one time, since the
        secret is never part of a response afterwards.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        endpoint = serializer.save(**self.household_kwargs())
        data = dict(serializer.data, secret=endpoint.secret)
        return Response(
            data,
            status=status.HTTP_201_CREATED,
            headers=self.get_success_headers(serializer.data),
        )


class CaregiverViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Caregiver accounts of the active household only, and only for its owner.
    Accounts in any other role, other households' members, and anything with
    staff or superuser status, are not reachable here at all. There is no
    delete; access is withdrawn by setting `is_active` to false, the same way
    the user guide already tells an administrator to withdraw it.
    """

    owner_only = True
    serializer_class = serializers.CaregiverSerializer
    filterset_fields = ("is_active",)
    ordering_fields = ("username", "date_joined")
    ordering = "username"

    def get_queryset(self):
        return (
            get_user_model()
            .objects.filter(
                groups__name=settings.NESTURE["CAREGIVER_GROUP_NAME"],
                memberships__household=getattr(self.request, "household", None),
                memberships__role=Membership.CAREGIVER,
                is_staff=False,
                is_superuser=False,
            )
            .select_related("settings")
        )

    def create(self, request, *args, **kwargs):
        """
        Create a caregiver and return their API key this one time.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        data = dict(serializer.data, api_key=user.settings.api_key().key)
        return Response(
            data,
            status=status.HTTP_201_CREATED,
            headers=self.get_success_headers(serializer.data),
        )
