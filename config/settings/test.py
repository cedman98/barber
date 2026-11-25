from .base import *  # noqa: F403

SECRET_KEY = "insecure-test-only-key"
DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
