"""The development backend prints the real text; production refuses it."""

import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings.checks import CONSOLE_BACKEND, require_real_backend


def test_production_refuses_the_console_backend():
    with pytest.raises(ImproperlyConfigured):
        require_real_backend(CONSOLE_BACKEND)


def test_the_console_backend_prints_the_real_text(capsys):
    from types import SimpleNamespace

    from barber.notifications.backends import ConsoleBackend

    message = SimpleNamespace(channel="sms", to="+4915000000001", subject="", body="Code 123456")
    ConsoleBackend().send(message)

    assert "Code 123456" in capsys.readouterr().out
