"""The notification interface (ADR-0006): one backend class, chosen by NOTIFICATION_BACKEND.

A backend delivers one Message and raises if it could not. No real SMS or email provider is
chosen yet, so the only backend is the one that records instead of sending.
"""

from abc import ABC, abstractmethod


class NotificationBackend(ABC):
    @abstractmethod
    def send(self, message):
        """Deliver the Message by its channel (SMS or email) to ``message.to``. Raise on failure."""


class RecordingBackend(NotificationBackend):
    """Sends nothing. The stored Message is the record (default in development and tests)."""

    def send(self, message):
        return None


class ConsoleBackend(NotificationBackend):
    """Development only: prints the real text, so codes and links can be used locally.

    Stored Messages have secrets blanked, so without this a developer could not finish a booking.
    Never in production: config.settings.checks refuses it there.
    """

    def send(self, message):
        print(f"--- {message.channel} to {message.to}: {message.subject}\n{message.body}\n---")
