import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils.functional import Promise


def test_user_model_is_accounts_user():
    assert get_user_model()._meta.label == "accounts.User"


@pytest.mark.django_db
def test_database_is_postgresql():
    assert connection.vendor == "postgresql"


@pytest.mark.django_db
def test_admin_login_page_renders(client):
    response = client.get("/admin/login/", HTTP_HOST=settings.PLATFORM_DOMAIN)
    assert response.status_code == 200


def test_prod_settings_require_secret_key():
    env = {k: v for k, v in os.environ.items() if k != "SECRET_KEY"}
    env["DATABASE_URL"] = "postgres://u:p@localhost/db"
    env["ALLOWED_HOSTS"] = "example.com"
    result = subprocess.run(
        [sys.executable, "-c", "import config.settings.prod"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr


def test_language_names_are_lazy_translatable():
    assert all(isinstance(name, Promise) for _code, name in settings.LANGUAGES)
