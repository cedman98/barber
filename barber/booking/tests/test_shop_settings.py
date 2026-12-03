"""Shop settings that the availability rules depend on (spec section 2 and the decision of
3 Dec 2026): the Start-time Grid must divide 60."""

import pytest
from django.core.exceptions import ValidationError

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
