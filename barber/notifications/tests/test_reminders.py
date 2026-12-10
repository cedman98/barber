"""Spec section 5: the Reminder, 24 hours before the start.

Sent for a Booked Appointment of a Client whose Shop has Reminders on, starting in 23 to 25 hours,
not yet reminded, and made at least 24 hours before it starts. The Appointment is Ali's Skin fade
on Monday 2027-03-08 at 10:00 Berlin time (``START``), by default made three days ahead.
``send_reminders(now=...)`` is what the daily run calls.
"""

import datetime

import pytest
from django.core.management import call_command

from barber.booking.tests.helpers import MON
from barber.clients.tests.support import (
    DAY,
    HOUR,
    MINUTE,
    PHONE,
    appointment_via_link,
    at,
    av,
    cl,
    link_tokens,
    make_client,
    mentions_date,
    messages,
    nm,
    on,
    only_message,
    retention,
    set_status,
)
from barber.tenancy.context import shop_context

START = at("10:00")


def reminders(shop):
    return messages(shop.shop, "REMINDER")


def book(shop, client, *, made=None, start=START, by_staff=False, barber=None, service=None):
    """An Appointment for the Client, made at ``made`` (default: three days before the start)."""
    made = start - 3 * DAY if made is None else made
    barber = barber or shop.ali
    service = service or shop.skin_fade
    if by_staff:
        return av.book_by_staff(service, barber, start, now=made, client=client).appointment
    return av.book_online(service, start, barber, now=made, client=client)


@pytest.fixture
def client(shop):
    return make_client(shop.shop)


# --- The window: 23 to 25 hours before the start ------------------------------------------------


def test_a_reminder_is_sent_24_hours_before_the_start(shop, client, committed):
    with committed():
        appointment = book(shop, client)

    assert on.send_reminders(now=START - 24 * HOUR) == 1

    message = only_message(shop.shop, "REMINDER")
    assert message.appointment == appointment
    assert message.client == client
    assert (message.channel, message.to) == (cl.Client.Channel.SMS, PHONE)
    assert message.status == nm.Message.Status.SENT


@pytest.mark.parametrize(
    ("minutes_before", "sent"),
    [
        (26 * 60, False),
        (25 * 60 + 1, False),
        (25 * 60 - 1, True),
        (24 * 60, True),
        (23 * 60 + 1, True),
        (23 * 60 - 1, False),
        (12 * 60, False),
        (60, False),
    ],
    ids=lambda v: str(v),
)
def test_a_reminder_goes_out_only_between_23_and_25_hours_before_the_start(
    shop, client, committed, minutes_before, sent
):
    with committed():
        book(shop, client)

    count = on.send_reminders(now=START - minutes_before * MINUTE)

    assert count == (1 if sent else 0)
    assert len(reminders(shop)) == (1 if sent else 0)


def test_a_reminder_is_sent_only_once_however_often_the_run_repeats(shop, client, committed):
    with committed():
        book(shop, client)

    first = on.send_reminders(now=START - 24 * HOUR)
    again = on.send_reminders(now=START - 24 * HOUR + 30 * MINUTE)

    assert (first, again) == (1, 0)
    assert len(reminders(shop)) == 1


def test_each_appointment_in_the_window_gets_its_own_reminder(shop, committed):
    kai = make_client(shop.shop, phone=PHONE)
    mo = make_client(shop.shop, phone="+4915187654321")
    with committed():
        book(shop, kai, start=at("10:00"))
        book(shop, mo, start=at("10:30"))
        # 16:00 is free (Ali works 15:00-19:00) and 30 hours away, out of the window.
        book(shop, make_client(shop.shop, phone="+4915100000003"), start=at("16:00", MON))

    count = on.send_reminders(now=at("10:00") - 24 * HOUR)

    assert count == 2
    assert {m.client_id for m in reminders(shop)} == {kai.pk, mo.pk}


def test_a_reminder_for_an_appointment_whose_day_has_not_come_is_left_for_later(
    shop, client, committed
):
    with committed():
        book(shop, client)

    assert on.send_reminders(now=START - 3 * DAY) == 0
    assert on.send_reminders(now=START - 24 * HOUR) == 1


# --- No Reminder for an Appointment made less than 24 hours ahead -------------------------------


def test_an_appointment_made_exactly_24_hours_ahead_gets_a_reminder(shop, client, committed):
    with committed():
        book(shop, client, made=START - 24 * HOUR)

    assert on.send_reminders(now=START - 24 * HOUR) == 1


def test_an_appointment_made_23_hours_59_minutes_ahead_gets_no_reminder(shop, client, committed):
    with committed():
        book(shop, client, made=START - 23 * HOUR - 59 * MINUTE)

    sent = [
        on.send_reminders(now=START - 23 * HOUR - 59 * MINUTE),
        on.send_reminders(now=START - 23 * HOUR - 30 * MINUTE),
        on.send_reminders(now=START - 23 * HOUR),
    ]

    assert sent == [0, 0, 0]
    assert reminders(shop) == []


def test_an_appointment_made_two_hours_ahead_gets_no_reminder(shop, client, committed):
    with committed():
        book(shop, client, made=START - 2 * HOUR)

    assert on.send_reminders(now=START - 24 * HOUR) == 0
    assert on.send_reminders(now=START - 90 * MINUTE) == 0
    assert reminders(shop) == []


def test_a_staff_entry_made_in_advance_gets_a_reminder_and_a_late_one_does_not(shop, committed):
    early = make_client(shop.shop, phone=PHONE)
    late = make_client(shop.shop, phone="+4915187654321")
    with committed():
        book(shop, early, start=at("10:00"), by_staff=True, made=at("10:00") - 2 * DAY)
        book(shop, late, start=at("11:00"), by_staff=True, made=at("11:00") - 5 * HOUR)

    on.send_reminders(now=at("10:30") - 24 * HOUR)

    assert [m.client_id for m in reminders(shop)] == [early.pk]


# --- Which Appointments --------------------------------------------------------------------------


def test_a_cancelled_appointment_gets_no_reminder(shop, client, committed):
    with committed():
        appointment = book(shop, client)
    av.cancel(appointment, by_staff=True, now=START - 2 * DAY)

    assert on.send_reminders(now=START - 24 * HOUR) == 0


@pytest.mark.parametrize("outcome", ["COMPLETED", "NO_SHOW"])
def test_an_appointment_that_already_has_an_outcome_gets_no_reminder(
    shop, client, committed, outcome
):
    with committed():
        appointment = book(shop, client)
    set_status(appointment, outcome)

    assert on.send_reminders(now=START - 24 * HOUR) == 0


def test_an_appointment_without_a_client_gets_no_reminder(shop, committed):
    with committed():
        book(shop, None, by_staff=True)

    assert on.send_reminders(now=START - 24 * HOUR) == 0


def test_an_appointment_whose_client_was_deleted_gets_no_reminder(shop, client, committed):
    with committed():
        book(shop, client)
    retention.delete_client(client)

    assert on.send_reminders(now=START - 24 * HOUR) == 0


def test_a_reminder_is_not_sent_for_an_appointment_in_the_past(shop, client, committed):
    with committed():
        book(shop, client)

    assert on.send_reminders(now=START + HOUR) == 0


# --- Each Shop can switch Reminders off ---------------------------------------------------------


def test_reminders_are_on_by_default(shop):
    assert shop.shop.reminders_enabled is True


def test_a_shop_with_reminders_switched_off_sends_none(shop, client, committed):
    with committed():
        book(shop, client)
    shop.configure(reminders_enabled=False)

    assert on.send_reminders(now=START - 24 * HOUR) == 0
    assert reminders(shop) == []


def test_switching_reminders_back_on_sends_them_while_the_window_is_open(shop, client, committed):
    with committed():
        book(shop, client)
    shop.configure(reminders_enabled=False)
    on.send_reminders(now=START - 24 * HOUR)

    shop.configure(reminders_enabled=True)

    assert on.send_reminders(now=START - 24 * HOUR + 10 * MINUTE) == 1


def test_switching_reminders_off_does_not_stop_confirmations_changes_or_cancellations(
    shop, client, committed
):
    shop.configure(reminders_enabled=False)

    with committed():
        appointment = book(shop, client)
    with committed():
        av.reschedule(appointment, at("11:00"), by_staff=False, now=START - 3 * DAY)
    with committed():
        av.cancel(appointment, by_staff=False, now=START - 3 * DAY)

    kinds = [m.kind for m in messages(shop.shop)]
    assert kinds == [
        nm.Message.Kind.CONFIRMATION,
        nm.Message.Kind.CHANGE,
        nm.Message.Kind.CANCELLATION,
    ]


# --- What the Reminder says ---------------------------------------------------------------------


def test_the_reminder_goes_to_the_email_of_a_client_who_chose_email(shop, committed):
    client = make_client(shop.shop, channel="EMAIL", email="kai@example.org")
    with committed():
        book(shop, client)

    on.send_reminders(now=START - 24 * HOUR)

    message = only_message(shop.shop, "REMINDER")
    assert (message.channel, message.to) == (cl.Client.Channel.EMAIL, "kai@example.org")
    assert message.subject


def test_the_reminder_names_the_shop_service_barber_and_local_time(shop, committed):
    client = make_client(shop.shop, language="en")
    with committed():
        book(shop, client)

    on.send_reminders(now=START - 24 * HOUR)

    body = only_message(shop.shop, "REMINDER").body
    assert shop.shop.name in body
    assert "Skin fade" in body
    assert "Ali" in body
    assert "10:00" in body
    assert mentions_date(body, MON)


def test_the_reminder_is_in_the_clients_language(shop, committed):
    german = make_client(shop.shop, language="de")
    with committed():
        book(shop, german, service=shop.beard_trim, barber=shop.ben)

    on.send_reminders(now=START - 24 * HOUR)

    message = only_message(shop.shop, "REMINDER")
    assert message.language == "de"
    assert "Bartpflege" in message.body


def test_the_reminder_carries_a_manage_link_that_opens_the_appointment(shop, client, committed):
    with committed():
        appointment = book(shop, client)

    on.send_reminders(now=START - 24 * HOUR)

    message = only_message(shop.shop, "REMINDER")
    assert appointment_via_link(message, now=START - 24 * HOUR) == appointment


def test_the_reminder_gives_the_local_time_on_a_summer_time_day(shop, client, committed):
    summer = at("10:00", datetime.date(2027, 3, 29))  # 08:00 UTC
    with committed():
        book(shop, client, start=summer)

    on.send_reminders(now=summer - 24 * HOUR)

    body = only_message(shop.shop, "REMINDER").body
    assert "10:00" in body
    assert "08:00" not in body


@pytest.mark.parametrize(
    ("real_minutes_before", "sent"),
    [(24 * 60 + 30, True), (22 * 60 + 30, False)],
    ids=["24.5 real hours before", "22.5 real hours before"],
)
def test_the_reminder_window_counts_real_hours_across_the_switch_to_summer_time(
    shop, client, committed, real_minutes_before, sent
):
    """Sunday 2027-03-28 10:00 is 08:00 UTC (summer time began at 03:00 that morning). Saturday
    08:30 on the wall clock is 24.5 real hours before it, but 25.5 on a naive wall-clock count;
    Saturday 10:30 is 22.5 real hours before it, but 23.5 on a naive count."""
    start = at("10:00", datetime.date(2027, 3, 28)).astimezone(datetime.UTC)
    with committed():
        book(shop, client, start=start, made=start - 4 * DAY, by_staff=True)

    now = start - datetime.timedelta(minutes=real_minutes_before)

    assert on.send_reminders(now=now) == (1 if sent else 0)


# --- A Reminder follows a rescheduled Appointment -----------------------------------------------

TUESDAY = datetime.date(2027, 3, 9)
NEW_START = at("10:00", TUESDAY)  # Ali works Tuesdays 10:00-14:00 and 15:00-19:00


def test_a_reminder_that_was_already_sent_is_sent_again_for_the_new_time(shop, client, committed):
    with committed():
        appointment = book(shop, client)  # Monday 10:00, made three days ahead
    on.send_reminders(now=START - 24 * HOUR)
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=START - 12 * HOUR)

    assert on.send_reminders(now=NEW_START - 24 * HOUR) == 1

    assert len(reminders(shop)) == 2
    newest = reminders(shop)[-1]
    assert newest.appointment == appointment
    assert "10:00" in newest.body
    assert mentions_date(newest.body, TUESDAY)


def test_the_new_reminder_is_sent_only_once_however_often_the_run_repeats(shop, client, committed):
    with committed():
        appointment = book(shop, client)
    on.send_reminders(now=START - 24 * HOUR)
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=START - 12 * HOUR)

    first = on.send_reminders(now=NEW_START - 24 * HOUR)
    again = on.send_reminders(now=NEW_START - 24 * HOUR + 30 * MINUTE)

    assert (first, again) == (1, 0)
    assert len(reminders(shop)) == 2


def test_an_appointment_moved_before_its_reminder_is_reminded_for_the_new_time_only(
    shop, client, committed
):
    with committed():
        appointment = book(shop, client)
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=START - 2 * DAY)

    assert on.send_reminders(now=START - 24 * HOUR) == 0  # the old time's window
    assert on.send_reminders(now=NEW_START - 24 * HOUR) == 1
    assert len(reminders(shop)) == 1


def test_a_reminder_is_not_repeated_for_the_old_time_after_the_move(shop, client, committed):
    with committed():
        appointment = book(shop, client)
    on.send_reminders(now=START - 24 * HOUR)
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=START - 12 * HOUR)

    assert on.send_reminders(now=START - 11 * HOUR) == 0


def test_an_appointment_moved_to_exactly_24_hours_ahead_gets_a_reminder(shop, client, committed):
    """The 24 hours count from the last change: moved at exactly 24 hours before the new start."""
    with committed():
        appointment = book(shop, client, start=at("15:00"))
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=NEW_START - 24 * HOUR)

    assert on.send_reminders(now=NEW_START - 24 * HOUR) == 1


def test_an_appointment_moved_to_less_than_24_hours_ahead_gets_no_reminder_for_the_new_time(
    shop, client, committed
):
    """Booked days ago, but the last change was made 23 hours 30 minutes before the new start."""
    with committed():
        appointment = book(shop, client, start=at("15:00"))
    changed_at = NEW_START - 23 * HOUR - 30 * MINUTE
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=changed_at)

    sent = [
        on.send_reminders(now=changed_at),
        on.send_reminders(now=NEW_START - 23 * HOUR),
    ]

    assert sent == [0, 0]
    assert reminders(shop) == []


def test_a_reminder_for_the_new_time_goes_with_a_fresh_manage_link(shop, client, committed):
    with committed():
        appointment = book(shop, client)
    on.send_reminders(now=START - 24 * HOUR)
    with committed():
        av.reschedule(appointment, NEW_START, by_staff=True, now=START - 12 * HOUR)
    on.send_reminders(now=NEW_START - 24 * HOUR)

    first, second = reminders(shop)

    assert not set(link_tokens(first)) & set(link_tokens(second))
    assert appointment_via_link(second, now=NEW_START - 24 * HOUR) == appointment


# --- The daily command --------------------------------------------------------------------------


def test_the_send_reminders_command_sends_reminders_for_tomorrows_appointments(shop, committed):
    """The command runs on the real clock: an Appointment starting in 24 hours, made days ago."""
    start = datetime.datetime.now(datetime.UTC) + 24 * HOUR
    client = make_client(shop.shop)
    with committed():
        av.book_by_staff(shop.skin_fade, shop.ali, start, now=start - 3 * DAY, client=client)

    with shop_context(None):
        call_command("send_reminders")

    assert len(reminders(shop)) == 1


def test_the_send_reminders_command_covers_every_shop(shop, other_shop, committed):
    start = datetime.datetime.now(datetime.UTC) + 24 * HOUR
    mine = make_client(shop.shop)
    theirs = make_client(other_shop.shop)
    with committed():
        av.book_by_staff(shop.skin_fade, shop.ali, start, now=start - 3 * DAY, client=mine)
    with shop_context(other_shop.shop), committed():
        av.book_by_staff(
            other_shop.skin_fade, other_shop.ali, start, now=start - 3 * DAY, client=theirs
        )

    with shop_context(None):
        call_command("send_reminders")

    assert [m.client_id for m in reminders(shop)] == [mine.pk]
    assert [m.client_id for m in reminders(other_shop)] == [theirs.pk]


def test_the_send_reminders_command_leaves_a_shop_with_reminders_off_alone(
    shop, other_shop, committed
):
    start = datetime.datetime.now(datetime.UTC) + 24 * HOUR
    with committed():
        av.book_by_staff(
            shop.skin_fade, shop.ali, start, now=start - 3 * DAY, client=make_client(shop.shop)
        )
    other_shop.configure(reminders_enabled=False)

    with shop_context(None):
        call_command("send_reminders")

    assert len(reminders(shop)) == 1
    assert reminders(other_shop) == []
