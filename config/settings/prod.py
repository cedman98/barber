from .base import *  # noqa: F403
from .base import NOTIFICATION_BACKEND, env
from .checks import require_real_backend

# Required, no defaults: a missing value must fail loudly.
SECRET_KEY = env("SECRET_KEY")
DATABASES = {"default": env.db("DATABASE_URL")}

DEBUG = False

# The recording backend sends nothing: Clients would never get their codes or Confirmations.
require_real_backend(NOTIFICATION_BACKEND)

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
# Trusts X-Forwarded-Proto from Caddy. gunicorn must only be reachable from Caddy on the
# internal Docker network, never published directly, or the header could be spoofed.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Caddy sets X-Real-IP to the connecting address, replacing any value a Client sent.
CLIENT_IP_HEADER = "HTTP_X_REAL_IP"
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
# No includeSubDomains and no preload: Shops own their domains and take them with them
# when they leave (ADR-0008). We must not commit a Shop's subdomains to HTTPS, or put its
# domain on browsers' preload lists, beyond our own hosting.
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]  # see the comment above

MIDDLEWARE = [*MIDDLEWARE]  # noqa: F405
MIDDLEWARE.insert(
    MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1,
    "whitenoise.middleware.WhiteNoiseMiddleware",
)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
