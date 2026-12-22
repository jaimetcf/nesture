from .base import *

SECRET_KEY = "CISECRETKEYIGUESS"

CREATE_DEFAULT_ADMIN = True
REQUIRE_2FA_FOR_STAFF = False
SIGNUP_ENABLED = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.0/howto/static-files/

STORAGES["staticfiles"][
    "BACKEND"
] = "django.contrib.staticfiles.storage.StaticFilesStorage"
