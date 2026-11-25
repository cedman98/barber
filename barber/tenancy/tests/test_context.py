"""The current-Shop context: nesting, restoring on exit, and thread isolation."""

import threading

import pytest
from django.db import connections

from barber.shops.models import Service
from barber.tenancy.context import NoCurrentShop, get_current_shop, shop_context


def test_there_is_no_current_shop_by_default():
    assert get_current_shop() is None


def test_current_shop_is_the_shop_of_the_active_context(shop_a):
    with shop_context(shop_a):
        assert get_current_shop() == shop_a


def test_nested_contexts_restore_each_outer_shop_on_the_way_out(shop_a, shop_b):
    """Spec 10."""
    seen = []
    with shop_context(shop_a):
        seen.append(get_current_shop())
        with shop_context(shop_b):
            seen.append(get_current_shop())
        seen.append(get_current_shop())
    seen.append(get_current_shop())

    assert seen == [shop_a, shop_b, shop_a, None]


def test_inner_context_decides_which_shops_rows_are_visible(shop_a, shop_b):
    """Spec 10."""
    from barber.shops.tests.factories import ServiceFactory

    service_a = ServiceFactory(shop=shop_a)
    service_b = ServiceFactory(shop=shop_b)

    with shop_context(shop_a):
        with shop_context(shop_b):
            assert list(Service.objects.all()) == [service_b]
        assert list(Service.objects.all()) == [service_a]


def test_exception_inside_context_leaves_no_current_shop(shop_a):
    """Spec 11."""
    with pytest.raises(RuntimeError), shop_context(shop_a):
        raise RuntimeError("boom")

    assert get_current_shop() is None


def test_exception_inside_inner_context_restores_the_outer_shop(shop_a, shop_b):
    """Spec 11."""
    with shop_context(shop_a):
        with pytest.raises(RuntimeError), shop_context(shop_b):
            raise RuntimeError("boom")

        assert get_current_shop() == shop_a


def test_new_thread_started_inside_a_shop_context_has_no_current_shop(shop_a):
    """Spec 12."""
    results = []

    def work():
        try:
            results.append(get_current_shop())
        finally:
            connections.close_all()

    with shop_context(shop_a):
        thread = threading.Thread(target=work)
        thread.start()
        thread.join()

    assert results == [None]


def test_query_in_a_new_thread_started_inside_a_shop_context_fails_closed(shop_a):
    """Spec 12."""
    results = []

    def work():
        try:
            Service.objects.count()
        except Exception as exc:  # collected so the main thread can assert on it
            results.append(exc)
        else:
            results.append(None)
        finally:
            connections.close_all()

    with shop_context(shop_a):
        thread = threading.Thread(target=work)
        thread.start()
        thread.join()

    assert len(results) == 1
    assert isinstance(results[0], NoCurrentShop)
