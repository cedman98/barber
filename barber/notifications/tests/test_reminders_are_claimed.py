"""Spec section 5: each Appointment's Reminder is claimed before it is sent, so two runs that
overlap (or a run repeated with the same ``now``) never send the same Reminder twice.
"""

import pytest

from barber.clients.tests.support import DAY, HOUR, at, av, make_client, messages, on

START = at("10:00")
RUN = START - 24 * HOUR


@pytest.fixture
def client(shop):
    return make_client(shop.shop)


def book(shop, client, start=START, barber=None):
    return av.book_by_staff(
        shop.skin_fade, barber or shop.ali, start, now=start - 3 * DAY, client=client
    ).appointment


def reminders(shop):
    return messages(shop.shop, "REMINDER")


def test_a_second_run_with_the_same_time_sends_no_second_reminder(shop, client, committed):
    with committed():
        book(shop, client)

    first = on.send_reminders(now=RUN)
    second = on.send_reminders(now=RUN)

    assert (first, second) == (1, 0)
    assert len(reminders(shop)) == 1


def test_a_run_that_starts_while_another_is_sending_does_not_send_the_same_reminder_again(
    shop, client, committed, monkeypatch
):
    """The second run begins in the middle of the first one's send, as an overlapping run would."""
    from barber.notifications import appointments

    with committed():
        book(shop, client)
    real_send = appointments.send
    overlapping = []
    started = []

    def send_and_overlap(*args, **kwargs):
        if not started:
            started.append(True)
            overlapping.append(on.send_reminders(now=RUN))  # the other run, already underway
        return real_send(*args, **kwargs)

    monkeypatch.setattr(appointments, "send", send_and_overlap)

    first = on.send_reminders(now=RUN)

    assert overlapping == [0]
    assert first == 1
    assert len(reminders(shop)) == 1


def test_the_claim_is_recorded_on_the_appointment(shop, client, committed):
    with committed():
        appointment = book(shop, client)

    on.send_reminders(now=RUN)

    appointment.refresh_from_db()
    assert appointment.reminded_for == appointment.starts_at


def test_a_rescheduled_appointment_is_claimed_and_reminded_again_for_the_new_time(
    shop, client, committed
):
    with committed():
        appointment = book(shop, client)
    on.send_reminders(now=RUN)

    with committed():
        av.reschedule(appointment, at("11:30"), by_staff=True, now=RUN + HOUR)
    again = on.send_reminders(now=at("11:30") - 24 * HOUR)
    once_more = on.send_reminders(now=at("11:30") - 24 * HOUR)

    assert (again, once_more) == (1, 0)
    assert len(reminders(shop)) == 2
