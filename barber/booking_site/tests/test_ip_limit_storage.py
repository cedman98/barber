"""The per-IP limit on starting online bookings survives a restart (counter spec, section 1).

The counts are kept in the database, not in one process's memory, so clearing the cache (what a
restart does to a per-process cache) does not give a fresh allowance.
"""

from django.core.cache import cache

from barber.booking_site.tests.support import (
    A_HOST,
    details_form,
    details_url,
    verification_messages,
)


def _phone(index):
    return f"+49151000{index:05d}"


def _start(web, world, committed, index, ip="10.0.0.1"):
    with committed():
        return web.post(
            details_url(world),
            details_form(phone=_phone(index)),
            HTTP_HOST=A_HOST,
            REMOTE_ADDR=ip,
        )


def test_the_eleventh_start_from_one_address_is_refused_even_after_a_restart(world, web, committed):
    for index in range(10):
        assert _start(web, world, committed, index).status_code == 302

    cache.clear()
    response = _start(web, world, committed, 10)

    assert response.status_code != 302
    assert response.status_code < 500
    assert len(verification_messages(world)) == 10


def test_starts_before_and_after_a_restart_add_up_to_the_limit(world, web, committed):
    for index in range(5):
        _start(web, world, committed, index)
    cache.clear()
    for index in range(5, 10):
        _start(web, world, committed, index)

    assert _start(web, world, committed, 10).status_code != 302


def test_a_restart_does_not_take_away_another_addresses_allowance(world, web, committed):
    for index in range(10):
        _start(web, world, committed, index)
    cache.clear()

    other = _start(web, world, committed, 10, ip="10.0.0.2")

    assert other.status_code == 302
