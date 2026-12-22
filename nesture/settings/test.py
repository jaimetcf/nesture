from .base import *

SECRET_KEY = "TESTS"

CREATE_DEFAULT_ADMIN = True
REQUIRE_2FA_FOR_STAFF = False
SIGNUP_ENABLED = True

# Password hasher configuration
# See https://docs.djangoproject.com/en/5.0/ref/settings/#password-hashers
# See https://docs.djangoproject.com/en/5.0/topics/testing/overview/#password-hashing

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Email
# https://docs.djangoproject.com/en/5.0/topics/email/

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Axes configuration
# See https://django-axes.readthedocs.io/en/latest/4_configuration.html

AXES_ENABLED = False

# We want to test the home assistant middleware

ENABLE_HOME_ASSISTANT_SUPPORT = True

# Test runner
# Saves result counts for the summary printed by the Gulp tasks.

TEST_RUNNER = "nesture.test_runner.SummaryTestRunner"
