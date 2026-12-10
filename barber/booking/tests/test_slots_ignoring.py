"""``availability.slots(..., ignoring=appointment)``: Slots as if that Appointment were not there.

Used when a Client moves their own Appointment through the Manage Link, so that moving it by
15 minutes is offered. Ali has Skin fade at 10:00 on Monday 2027-03-08. Now is Mon 2027-03-01 08:00.
"""

import pytest

from barber.booking.tests.factories import make_appointment
from barber.booking.tests.helpers import MON, NOW, at, av, booking, hhmm


def ali_slots(shop, **kwargs):
    return hhmm(av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW, **kwargs))


def test_without_ignoring_the_appointments_own_time_is_not_offered(shop):
    make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert "10:00" not in ali_slots(shop)
    assert "10:15" not in ali_slots(shop)


def test_ignoring_an_appointment_offers_its_own_time_again(shop):
    own = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert "10:00" in ali_slots(shop, ignoring=own)


def test_ignoring_an_appointment_offers_a_time_overlapping_it_so_it_can_move_by_15_minutes(shop):
    own = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    assert "10:15" in ali_slots(shop, ignoring=own)


def test_ignoring_one_appointment_still_blocks_times_overlapping_another_appointment(shop):
    own = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    make_appointment(shop.ali, shop.skin_fade, at("11:30"))

    offered = ali_slots(shop, ignoring=own)

    assert "11:30" not in offered
    assert "11:15" not in offered  # would run into the other Appointment
    assert "10:15" in offered


def test_ignoring_an_appointment_changes_nothing_for_the_other_barber(shop):
    own = make_appointment(shop.ali, shop.skin_fade, at("10:00"))
    before = hhmm(av.slots(shop.skin_fade, MON, barber=shop.ben, now=NOW))

    after = hhmm(av.slots(shop.skin_fade, MON, barber=shop.ben, now=NOW, ignoring=own))

    assert after == before


def test_ignoring_does_not_cancel_or_move_the_appointment(shop):
    own = make_appointment(shop.ali, shop.skin_fade, at("10:00"))

    ali_slots(shop, ignoring=own)

    own.refresh_from_db()
    assert own.starts_at == at("10:00")
    assert own.status == booking.Appointment.Status.BOOKED


def test_ignoring_another_shops_appointment_raises_wrong_shop(shop, other_shop):
    foreign = make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    with pytest.raises(av.WrongShop):
        av.slots(shop.skin_fade, MON, barber=shop.ali, now=NOW, ignoring=foreign)


def test_ignoring_another_shops_appointment_raises_wrong_shop_for_any_barber(shop, other_shop):
    foreign = make_appointment(other_shop.ali, other_shop.skin_fade, at("10:00"))

    with pytest.raises(av.WrongShop):
        av.slots(shop.skin_fade, MON, now=NOW, ignoring=foreign)
