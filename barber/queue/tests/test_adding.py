"""Spec section 1: a Walk-in has a name, Barber, Service and time added; the Barber's duration is
copied at that moment; the Barber must offer the Service; the Barber can change while Waiting."""

import pytest

from barber.booking.tests.factories import make_override
from barber.queue.tests.support import at, make_walk_in, order, queue_models, reload, status, wi

NOW = at("09:30")


def test_a_new_walk_in_is_waiting_with_the_time_it_was_added(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.skin_fade, now=NOW)

    assert walk_in.status == status("WAITING")
    assert walk_in.name == "Jonas"
    assert walk_in.added_at == NOW
    assert walk_in.barber == shop.ali
    assert walk_in.service == shop.skin_fade
    assert walk_in.shop == shop.shop


def test_a_new_walk_in_is_not_a_squeeze_in_and_has_not_started_or_finished(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.skin_fade, now=NOW)

    assert (walk_in.squeeze_in, walk_in.started_at, walk_in.finished_at) == (False, None, None)


def test_a_new_walk_in_goes_to_the_end_of_the_queue(shop):
    wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    wi.add("Second", shop.ben, shop.skin_fade, now=at("09:05"))
    wi.add("Third", shop.ali, shop.skin_fade, now=at("09:10"))

    assert order(wi.waiting(now=at("09:15"))) == ["First", "Second", "Third"]


def test_there_is_one_queue_for_the_whole_shop_across_barbers(shop):
    ali = wi.add("For Ali", shop.ali, shop.skin_fade, now=at("09:00"))
    ben = wi.add("For Ben", shop.ben, shop.skin_fade, now=at("09:05"))

    assert ali.position < ben.position


def test_the_walk_ins_duration_is_the_barbers_default_for_the_service(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.skin_fade, now=NOW)

    assert walk_in.duration_minutes == 30


def test_the_walk_ins_duration_is_the_barbers_own_override_for_the_service(shop):
    walk_in = wi.add("Jonas", shop.ben, shop.skin_fade, now=NOW)

    assert walk_in.duration_minutes == 45


def test_a_later_change_to_the_barbers_duration_does_not_change_an_existing_walk_in(shop):
    walk_in = wi.add("Jonas", shop.ben, shop.skin_fade, now=NOW)

    override = shop.ben.service_overrides.get(service=shop.skin_fade)
    override.duration_minutes = 60
    override.save()

    assert reload(walk_in).duration_minutes == 45


def test_a_barber_who_does_not_offer_the_service_cannot_take_the_walk_in(shop):
    with pytest.raises(wi.NotOffered):
        wi.add("Jonas", shop.ali, shop.beard_trim, now=NOW)

    assert queue_models.WalkIn.objects.count() == 0


def test_a_barber_whose_override_marks_the_service_not_offered_is_refused(shop):
    make_override(shop.ben, shop.colour, offered=False)

    with pytest.raises(wi.NotOffered):
        wi.add("Jonas", shop.ben, shop.colour, now=NOW)


def test_a_staff_entry_only_service_can_be_given_to_a_walk_in(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.colour, now=NOW)

    assert walk_in.duration_minutes == 90


def test_a_walk_in_can_be_added_outside_the_barbers_rota(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.skin_fade, now=at("07:00"))

    assert walk_in.status == status("WAITING")


# --- Changing the Barber while Waiting ----------------------------------------------------------


def test_the_barber_can_be_changed_while_the_walk_in_is_waiting(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.skin_fade, now=NOW)

    wi.change_barber(walk_in, shop.ben, now=NOW)

    assert reload(walk_in).barber == shop.ben


def test_changing_the_barber_copies_the_new_barbers_duration(shop):
    walk_in = wi.add("Jonas", shop.ali, shop.skin_fade, now=NOW)
    assert walk_in.duration_minutes == 30

    wi.change_barber(walk_in, shop.ben, now=NOW)

    assert reload(walk_in).duration_minutes == 45


def test_changing_the_barber_keeps_the_place_in_the_queue(shop):
    wi.add("First", shop.ali, shop.skin_fade, now=at("09:00"))
    middle = wi.add("Middle", shop.ali, shop.skin_fade, now=at("09:05"))
    wi.add("Last", shop.ali, shop.skin_fade, now=at("09:10"))

    wi.change_barber(middle, shop.ben, now=NOW)

    assert order(wi.waiting(now=NOW)) == ["First", "Middle", "Last"]


def test_changing_to_a_barber_who_does_not_offer_the_service_is_refused_and_changes_nothing(shop):
    walk_in = wi.add("Jonas", shop.ben, shop.beard_trim, now=NOW)

    with pytest.raises(wi.NotOffered):
        wi.change_barber(walk_in, shop.ali, now=NOW)

    kept = reload(walk_in)
    assert (kept.barber, kept.duration_minutes) == (shop.ben, 15)


@pytest.mark.parametrize("state", ["IN_THE_CHAIR", "COMPLETED", "LEFT"])
def test_the_barber_cannot_be_changed_once_the_walk_in_is_no_longer_waiting(shop, state):
    walk_in = make_walk_in(shop.ali, shop.skin_fade, state=state, started_at=at("09:00"))

    with pytest.raises(wi.NotWaiting):
        wi.change_barber(walk_in, shop.ben, now=NOW)

    assert reload(walk_in).barber == shop.ali
