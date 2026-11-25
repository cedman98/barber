from django.apps import AppConfig


class ShopSitesConfig(AppConfig):
    name = "barber.sites"
    label = "shop_sites"  # not "sites": django.contrib.sites uses that label
