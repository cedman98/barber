from django import template
from django.utils.formats import number_format
from django.utils.translation import gettext

register = template.Library()


@register.filter
def price(amount):
    """A price in euros. The translation decides where the symbol goes."""
    # English source "€%(amount)s", German "%(amount)s €".
    return gettext("€%(amount)s") % {"amount": number_format(amount, 2)}
