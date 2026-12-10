"""Settings shared by every environment. Environment-specific values come from env vars."""

from pathlib import Path

import environ
from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()

# SECRET_KEY is set per environment: dev/test have throwaway defaults, prod requires one.
DEBUG = env.bool("DEBUG", default=False)
# Every host is allowed here because ShopMiddleware is the host check: Shop domains can't be
# listed ahead of time, and unknown hosts get a 404 from the middleware (ADR-0009).
ALLOWED_HOSTS = ["*"]
USE_X_FORWARDED_HOST = False  # never trust X-Forwarded-Host for Shop resolution
DATABASES = {"default": env.db("DATABASE_URL")}

# The platform's own domain, which serves only the internal admin (ADR-0009).
# Shops are reached on their own domains.
PLATFORM_DOMAIN = env("PLATFORM_DOMAIN", default="admin.localhost")

INSTALLED_APPS = [
    "modeltranslation",  # must come before django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "barber.accounts",
    "barber.tenancy",
    "barber.shops",
    "barber.booking",
    "barber.clients",
    "barber.notifications",
    "barber.queue",
    "barber.sites",
    "barber.booking_site",
    "barber.counter",
]

MIDDLEWARE = [
    "barber.tenancy.middleware.ShopMiddleware",  # must be first (ADR-0009)
    "django.middleware.security.SecurityMiddleware",
    # prod.py inserts WhiteNoise here; in dev, runserver serves static files itself.
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls_platform"
SHOP_URLCONF = "config.urls_shop"
PLATFORM_URLCONF = "config.urls_platform"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

TIME_ZONE = "Europe/Berlin"
USE_TZ = True
USE_I18N = True
LANGUAGE_CODE = "de"
LANGUAGES = [("de", _("Deutsch")), ("en", _("English"))]
MODELTRANSLATION_DEFAULT_LANGUAGE = "de"
MODELTRANSLATION_FALLBACK_LANGUAGES = ("de",)
LOCALE_PATHS = [BASE_DIR / "locale"]

# The booking pages carry tokens in their URLs, so no page may leak its address to another site.
# "same-origin", not "no-referrer": with no-referrer browsers send "Origin: null" on form posts,
# and Django's CSRF check then refuses every form (found in a browser test, 10 Dec 2026).
SECURE_REFERRER_POLICY = "same-origin"
# The request.META key holding the Client's real IP when a proxy sets it (prod: "HTTP_X_REAL_IP",
# set by Caddy). None means REMOTE_ADDR. X-Forwarded-For is never used.
CLIENT_IP_HEADER = None

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# All sending goes through one notification interface (ADR-0006). No real provider is chosen yet,
# so the default only records Messages; set NOTIFICATION_BACKEND once one exists.
NOTIFICATION_BACKEND = env(
    "NOTIFICATION_BACKEND", default="barber.notifications.backends.RecordingBackend"
)
