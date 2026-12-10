"""A backend for tests that need sending to fail.

The spec names the recording backend but not the method a backend implements, so
``FlakyBackend`` is built on first access from ``RecordingBackend``: every public method it has
raises while ``failures_left`` is above zero, and otherwise does what the recording backend does.
Built lazily, so a missing backend fails the tests that use it and not collection.
"""

import inspect

_built = {}

# What the backend was handed, one entry per delivery attempt that reached it. Stored Messages have
# their codes and links blanked out (spec section 5), so the tests read the real text from here,
# as the Client would read it on their phone. Cleared before every test (see the clients conftest).
SENT = []


def recording_send(self, message):
    """Stands in for ``RecordingBackend.send``: still sends nothing, but notes what it was given."""
    SENT.append(
        {
            "pk": message.pk,
            "kind": message.kind,
            "channel": message.channel,
            "to": message.to,
            "subject": message.subject,
            "body": message.body,
        }
    )


def _build():
    from barber.notifications.backends import RecordingBackend

    names = [
        name
        for name, _member in inspect.getmembers(RecordingBackend, callable)
        if not name.startswith("_")
    ]
    assert names, "RecordingBackend has no public method to send with"
    attrs = {"failures_left": 0, "calls": 0}

    def wrap(original):
        def method(self, *args, **kwargs):
            Flaky.calls += 1
            if Flaky.failures_left > 0:
                Flaky.failures_left -= 1
                raise RuntimeError("The provider is down.")
            return original(self, *args, **kwargs)

        return method

    for name in names:
        attrs[name] = wrap(getattr(RecordingBackend, name))
    Flaky = type("FlakyBackend", (RecordingBackend,), attrs)
    return Flaky


def __getattr__(name):
    if name == "FlakyBackend":
        if "flaky" not in _built:
            _built["flaky"] = _build()
        return _built["flaky"]
    raise AttributeError(name)
