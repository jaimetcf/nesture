# -*- coding: utf-8 -*-
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, reverse_lazy

from . import account_views as accounts
from . import views

app_patterns = [
    path("login/", accounts.LoginView.as_view(), name="login"),
    path("login/verify/", accounts.LoginVerify.as_view(), name="login-verify"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path(
        "reset/",
        accounts.PasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            success_url=reverse_lazy("nesture:password_reset_complete")
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("", views.RootRouter.as_view(), name="root-router"),
    path("welcome/", views.Welcome.as_view(), name="welcome"),
    path("users/", views.UserList.as_view(), name="user-list"),
    path("users/add/", views.UserAdd.as_view(), name="user-add"),
    path("users/<int:pk>/edit/", views.UserUpdate.as_view(), name="user-update"),
    path("users/<int:pk>/unlock/", views.UserUnlock.as_view(), name="user-unlock"),
    path("users/<int:pk>/delete/", views.UserDelete.as_view(), name="user-delete"),
    path("user/password/", views.UserPassword.as_view(), name="user-password"),
    path("user/settings/", views.UserSettings.as_view(), name="user-settings"),
    path("user/add-device/", views.UserAddDevice.as_view(), name="user-add-device"),
    path("signup/", accounts.SignUp.as_view(), name="signup"),
    path("signup/sent/", accounts.SignUpSent.as_view(), name="signup-sent"),
    path(
        "signup/verify/<str:token>/",
        accounts.SignUpVerify.as_view(),
        name="signup-verify",
    ),
    path("household/members/", accounts.Members.as_view(), name="members"),
    path(
        "household/members/<int:pk>/role/",
        accounts.MemberRole.as_view(),
        name="member-role",
    ),
    path(
        "household/members/<int:pk>/remove/",
        accounts.MemberRemove.as_view(),
        name="member-remove",
    ),
    path(
        "household/invitations/<int:pk>/resend/",
        accounts.InvitationResend.as_view(),
        name="invitation-resend",
    ),
    path(
        "household/invitations/<int:pk>/revoke/",
        accounts.InvitationRevoke.as_view(),
        name="invitation-revoke",
    ),
    path("household/leave/", accounts.HouseholdLeave.as_view(), name="household-leave"),
    path(
        "invitations/<str:token>/",
        accounts.InvitationAccept.as_view(),
        name="invitation-accept",
    ),
    path("user/email/", accounts.EmailChange.as_view(), name="email-change"),
    path(
        "user/email/confirm/<str:token>/",
        accounts.EmailChangeConfirm.as_view(),
        name="email-change-confirm",
    ),
    path("user/delete/", accounts.AccountDelete.as_view(), name="user-delete-account"),
    path("user/tokens/", accounts.ApiTokens.as_view(), name="tokens"),
    path(
        "user/tokens/<int:pk>/revoke/",
        accounts.ApiTokenRevoke.as_view(),
        name="token-revoke",
    ),
    path(
        "user/tokens/default/revoke/",
        accounts.ApiTokenRevoke.as_view(),
        name="token-revoke-default",
    ),
    path("user/two-factor/", accounts.TwoFactor.as_view(), name="two-factor"),
    path(
        "user/two-factor/setup/",
        accounts.TwoFactorSetup.as_view(),
        name="two-factor-setup",
    ),
    path(
        "user/two-factor/disable/",
        accounts.TwoFactorChange.as_view(),
        name="two-factor-disable",
    ),
    path(
        "user/two-factor/recovery/",
        accounts.TwoFactorChange.as_view(regenerate=True),
        name="two-factor-recovery",
    ),
    path("household/switch/", views.HouseholdSwitch.as_view(), name="household-switch"),
    path("settings/", views.HouseholdSettings.as_view(), name="household-settings"),
]

urlpatterns = [
    path("admin/login/", accounts.AdminLogin.as_view()),
    path("admin/", admin.site.urls),
    path("", include("api.urls", namespace="api")),
    path("", include((app_patterns, "nesture"), namespace="nesture")),
    path("user/lang", include("django.conf.urls.i18n")),
    path("", include("core.urls", namespace="core")),
    path("", include("dashboard.urls", namespace="dashboard")),
    path("", include("reports.urls", namespace="reports")),
]

# Uploaded files are served through a view that checks the household, in
# development as well as production, instead of straight from MEDIA_ROOT.
urlpatterns += [
    path(
        settings.MEDIA_URL.lstrip("/") + "<path:path>",
        views.ProtectedMedia.as_view(),
        name="media",
    ),
]
