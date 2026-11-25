"""The current Shop, held in a context variable (ADR-0009).

A ContextVar is per thread and per async task, so a new thread starts with no current Shop.
"""

import contextvars
from contextlib import contextmanager

_current_shop = contextvars.ContextVar("current_shop", default=None)


class NoCurrentShop(Exception):
    """Shop-owned data was accessed with no current Shop. Enter ``shop_context(shop)`` first."""


class CrossShopAccess(Exception):
    """An attempt to read, write or delete data that belongs to another Shop."""


def get_current_shop():
    return _current_shop.get()


def require_current_shop():
    shop = _current_shop.get()
    if shop is None:
        raise NoCurrentShop("No current Shop. Enter shop_context(shop) before using Shop data.")
    return shop


@contextmanager
def shop_context(shop):
    token = _current_shop.set(shop)
    try:
        yield shop
    finally:
        _current_shop.reset(token)
