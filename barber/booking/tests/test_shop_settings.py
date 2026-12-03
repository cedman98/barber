"""Shop settings that the availability rules depend on (spec section 2 and the decision of
3 Dec 2026): the Start-time Grid must divide 60."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from barber.shops.tests.factories import ShopFactory


def shop_with_grid(minutes):
    shop = ShopFactory(slug=f"grid-{minutes}")
    shop.slot_grid_minutes = minutes
    return shop


@pytest.mark.parametrize("minutes", [5, 10, 15, 20, 30, 60])
def test_a_start_time_grid_that_divides_60_is_accepted(db, minutes):
    shop_with_grid(minutes).full_clean()


@pytest.mark.parametrize("minutes", [7, 45, 25, 40, 90])
def test_a_start_time_grid_that_does_not_divide_60_is_rejected(db, minutes):
    with pytest.raises(ValidationError) as rejected:
        shop_with_grid(minutes).full_clean()

    assert "slot_grid_minutes" in rejected.value.message_dict


@pytest.mark.parametrize("minutes", [0, 7])
def test_the_database_refuses_a_start_time_grid_that_does_not_divide_60_without_validation(
    db, minutes
):
    """Saved directly, as a script or the shell would: no full_clean runs."""
    shop = shop_with_grid(minutes)

    with pytest.raises(IntegrityError), transaction.atomic():
        shop.save()


@pytest.mark.parametrize("minutes", [0, 7])
def test_a_refused_start_time_grid_leaves_the_stored_grid_unchanged(db, minutes):
    shop = ShopFactory(slug="grid-kept")
    stored = shop.slot_grid_minutes
    shop.slot_grid_minutes = minutes

    with pytest.raises(IntegrityError), transaction.atomic():
        shop.save()

    shop.refresh_from_db()
    assert shop.slot_grid_minutes == stored


@pytest.mark.parametrize("minutes", [5, 15, 60])
def test_the_database_accepts_a_start_time_grid_that_divides_60(db, minutes):
    shop = shop_with_grid(minutes)

    shop.save()

    shop.refresh_from_db()
    assert shop.slot_grid_minutes == minutes
