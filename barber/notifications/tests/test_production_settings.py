"""Production must never run with the recording backend, which sends nothing: Clients would never
get their codes or Confirmations while the Shop believed they had. ``config.settings.prod`` refuses
to load with it (``ImproperlyConfigured``); the rule itself is
``config.settings.checks.require_real_backend(value)``.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

RECORDING = "barber.notifications.backends.RecordingBackend"
REAL = "provider.sms.EuSmsBackend"
ROOT = Path(__file__).resolve().parents[3]


def test_the_recording_backend_is_refused_in_production():
    from config.settings.checks import require_real_backend

    with pytest.raises(ImproperlyConfigured):
        require_real_backend(RECORDING)


def test_a_real_backend_is_accepted_in_production():
    from config.settings.checks import require_real_backend

    require_real_backend(REAL)  # does not raise


def import_prod_settings(backend):
    """Load config.settings.prod in a fresh process, as the production server would."""
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "SECRET_KEY": "not-a-real-secret-for-a-test",
        "DATABASE_URL": "postgres://user:pass@localhost:5432/barber",
        "NOTIFICATION_BACKEND": backend,
    }
    return subprocess.run(
        [sys.executable, "-c", "import config.settings.prod"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_production_settings_refuse_to_load_with_the_recording_backend():
    result = import_prod_settings(RECORDING)

    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr


def test_production_settings_load_with_a_real_backend():
    result = import_prod_settings(REAL)

    assert result.returncode == 0, result.stderr


def test_the_test_settings_still_use_the_recording_backend(settings):
    assert settings.NOTIFICATION_BACKEND == RECORDING
