"""A Shop-owned row may only point at rows of its own Shop (ADR-0005, ADR-0007, ADR-0009).

Django follows foreign keys with an unscoped manager, so ``ShopOwnedModel.save`` and
``bulk_create`` refuse a link to another Shop's row. Shop A is the current Shop in every test;
Shop B is an identical Shop whose rows must never be reachable from A.
"""

import datetime

import pytest

from barber.booking.tests.factories import make_fixture_shop
from barber.tenancy.context import CrossShopAccess, shop_context

UTC = datetime.UTC
START = datetime.datetime(2027, 3, 8, 10, 0, tzinfo=UTC)
END = datetime.datetime(2027, 3, 8, 10, 30, tzinfo=UTC)

# (model, link field, which row of the fixture Shop the link points at)
LINKS = [
    ("booking.Appointment", "service", "skin_fade"),
    ("booking.Appointment", "barber", "ali"),
    ("shops.BarberServiceOverride", "barber", "ali"),
    ("shops.BarberServiceOverride", "service", "skin_fade"),
    ("booking.RotaInterval", "pattern", "ali_pattern"),
    ("booking.RotaPattern", "barber", "ali"),
    ("booking.Absence", "barber", "ali"),
    ("queue.WalkIn", "barber", "ali"),
    ("queue.WalkIn", "service", "skin_fade"),
    ("booking.Appointment", "client", "client"),
    ("clients.ClientNote", "client", "client"),
    ("notifications.Message", "client", "client"),
    ("notifications.Message", "appointment", "appointment"),
]


def with_clients(world):
    """Give a fixture world a ``client`` and an ``appointment`` that are made on first use, so a
    missing Clients app fails only the tests that need them."""

    class WorldWithClients(type(world)):
        def __getattr__(self, name):
            from barber.clients.tests.support import appointment_of, make_client

            if name == "client":
                self.client = make_client(self.shop, phone="+4915199990000")
                return self.client
            if name == "appointment":
                with shop_context(self.shop):
                    self.appointment = appointment_of(
                        self, self.client, start=START + datetime.timedelta(days=2)
                    )
                return self.appointment
            raise AttributeError(name)

    world.__class__ = WorldWithClients
    return world


@pytest.fixture
def own(db):
    """Shop A's world. The test runs inside Shop A's context."""
    world = with_clients(make_fixture_shop())
    with shop_context(world.shop):
        yield world


@pytest.fixture
def foreign(own):
    """Shop B's world, with the same names and hours as Shop A."""
    return with_clients(make_fixture_shop(name="Fadenlicht Fixture", slug="other-fixture-shop"))


def model_class(label):
    from django.apps import apps

    return apps.get_model(label)


def row_kwargs(label, own, field, target):
    """Valid values for a new row of Shop A, where ``field`` points at ``target``."""
    links = {
        "barber": own.ali,
        "service": own.skin_fade,
        "pattern": own.ali_pattern,
    }
    extra = {
        "booking.Appointment": {
            "starts_at": START,
            "ends_at": END,
            "duration_minutes": 30,
            "price": "25.00",
            "source": "staff",
        },
        "shops.BarberServiceOverride": {},
        "booking.RotaInterval": {
            "weekday": 5,
            "start": datetime.time(10, 0),
            "end": datetime.time(12, 0),
        },
        "booking.RotaPattern": {"starts_on": datetime.date(2028, 1, 1)},
        "booking.Absence": {"starts_at": START, "ends_at": END},
        "queue.WalkIn": {
            "name": "Kai",
            "duration_minutes": 30,
            "added_at": START,
            "position": 1,
        },
        "clients.ClientNote": {"text": "Prefers scissors."},
        "notifications.Message": {"to": "+4915112345678", "body": "Hello"},
    }[label]
    wanted = {
        "booking.Appointment": ["barber", "service"],
        "shops.BarberServiceOverride": ["barber", "service"],
        "booking.RotaInterval": ["pattern"],
        "booking.RotaPattern": ["barber"],
        "booking.Absence": ["barber"],
        "queue.WalkIn": ["barber", "service"],
        "clients.ClientNote": [],
        "notifications.Message": [],
    }[label]
    kwargs = {name: links[name] for name in wanted} | extra
    kwargs[field] = target
    return kwargs


def ids(links):
    return [f"{label.split('.')[1]}.{field}" for label, field, _ in links]


# --- The link-guard: every link is known, and covered by the check ------------------------------


def shop_owned_links():
    from django.apps import apps

    from barber.tenancy.models import ShopOwnedModel

    return [
        (model, field)
        for model in apps.get_models()
        if issubclass(model, ShopOwnedModel)
        for field in model._meta.get_fields()
        if field.is_relation
        and field.concrete
        and field.name != "shop"
        and isinstance(field.related_model, type)
        and issubclass(field.related_model, ShopOwnedModel)
    ]


def test_every_link_between_shop_owned_models_is_a_reviewed_one():
    """A new link fails here until someone has added it to LINKS (and so to the tests below)."""
    found = {(m._meta.label, f.name) for m, f in shop_owned_links()}

    assert found == {(label, field) for label, field, _ in LINKS}


def test_every_link_between_shop_owned_models_is_a_plain_foreign_key():
    """The same-Shop check looks at foreign keys only. A one-to-one or many-to-many link between
    Shop-owned models would slip past it, so it must fail here until the check handles it."""
    not_foreign_keys = [
        f"{model._meta.label}.{field.name}"
        for model, field in shop_owned_links()
        if not field.many_to_one
    ]

    assert not_foreign_keys == []


# --- save() -------------------------------------------------------------------------------------


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_saving_a_row_that_links_to_another_shops_row_is_refused(
    own, foreign, label, field, target
):
    model = model_class(label)
    row = model(**row_kwargs(label, own, field, getattr(foreign, target)))

    with pytest.raises(CrossShopAccess):
        row.save()

    assert model.objects.filter(pk=row.pk).exists() is False


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_saving_a_row_that_links_to_another_shops_row_by_id_only_is_refused(
    own, foreign, label, field, target
):
    """The target is not loaded: only its id is set, as when a form posts an id."""
    model = model_class(label)
    kwargs = row_kwargs(label, own, field, getattr(own, target))
    del kwargs[field]
    kwargs[f"{field}_id"] = getattr(foreign, target).pk

    with pytest.raises(CrossShopAccess):
        model(**kwargs).save()


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_saving_a_row_that_links_to_the_same_shops_row_works(own, label, field, target):
    model = model_class(label)
    row = model(**row_kwargs(label, own, field, getattr(own, target)))

    row.save()

    assert model.objects.filter(pk=row.pk).exists()
    assert row.shop_id == own.shop.pk


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_saving_a_row_that_links_to_the_same_shops_row_by_id_only_works(own, label, field, target):
    model = model_class(label)
    kwargs = row_kwargs(label, own, field, getattr(own, target))
    del kwargs[field]
    kwargs[f"{field}_id"] = getattr(own, target).pk

    row = model(**kwargs)
    row.save()

    assert model.objects.filter(pk=row.pk).exists()


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_re_pointing_an_existing_row_at_another_shops_row_is_refused(
    own, foreign, label, field, target
):
    model = model_class(label)
    row = model(**row_kwargs(label, own, field, getattr(own, target)))
    row.save()
    setattr(row, field, getattr(foreign, target))

    with pytest.raises(CrossShopAccess):
        row.save()

    row.refresh_from_db()
    assert getattr(row, f"{field}_id") == getattr(own, target).pk


# --- bulk_create() ------------------------------------------------------------------------------


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_bulk_creating_a_row_that_links_to_another_shops_row_is_refused(
    own, foreign, label, field, target
):
    model = model_class(label)
    row = model(**row_kwargs(label, own, field, getattr(foreign, target)))
    before = model.objects.count()

    with pytest.raises(CrossShopAccess):
        model.objects.bulk_create([row])

    assert model.objects.count() == before


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_bulk_creating_a_row_that_links_to_another_shops_row_by_id_only_is_refused(
    own, foreign, label, field, target
):
    model = model_class(label)
    kwargs = row_kwargs(label, own, field, getattr(own, target))
    del kwargs[field]
    kwargs[f"{field}_id"] = getattr(foreign, target).pk
    before = model.objects.count()

    with pytest.raises(CrossShopAccess):
        model.objects.bulk_create([model(**kwargs)])

    assert model.objects.count() == before


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_bulk_creating_rows_that_link_to_the_same_shops_rows_works(own, label, field, target):
    model = model_class(label)
    row = model(**row_kwargs(label, own, field, getattr(own, target)))
    before = model.objects.count()

    model.objects.bulk_create([row])

    assert model.objects.count() == before + 1


def test_one_bad_link_in_a_bulk_create_means_no_row_is_written(own, foreign):
    Appointment = model_class("booking.Appointment")
    good = Appointment(**row_kwargs("booking.Appointment", own, "service", own.skin_fade))
    bad = Appointment(**row_kwargs("booking.Appointment", own, "service", foreign.skin_fade))
    bad.starts_at = START + datetime.timedelta(hours=3)
    bad.ends_at = END + datetime.timedelta(hours=3)

    with pytest.raises(CrossShopAccess):
        Appointment.objects.bulk_create([good, bad])

    assert Appointment.objects.count() == 0


# --- update() and bulk_update() -----------------------------------------------------------------


def saved_row(own, label, field, target):
    row = model_class(label)(**row_kwargs(label, own, field, getattr(own, target)))
    row.save()
    return row


def link_of(row, field):
    row.refresh_from_db()
    return getattr(row, f"{field}_id")


def update_link(row, label, field, value):
    return model_class(label).objects.filter(pk=row.pk).update(**{field: value})


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_updating_a_link_to_another_shops_row_is_refused_and_changes_nothing(
    own, foreign, label, field, target
):
    row = saved_row(own, label, field, target)

    with pytest.raises(CrossShopAccess):
        update_link(row, label, field, getattr(foreign, target))

    assert link_of(row, field) == getattr(own, target).pk


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_updating_a_link_to_another_shops_row_by_id_only_is_refused_and_changes_nothing(
    own, foreign, label, field, target
):
    row = saved_row(own, label, field, target)

    with pytest.raises(CrossShopAccess):
        update_link(row, label, f"{field}_id", getattr(foreign, target).pk)

    assert link_of(row, field) == getattr(own, target).pk


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_updating_a_link_to_the_same_shops_row_works(own, label, field, target):
    row = saved_row(own, label, field, target)

    assert update_link(row, label, field, getattr(own, target)) == 1


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_updating_a_link_to_the_same_shops_row_by_id_only_works(own, label, field, target):
    row = saved_row(own, label, field, target)

    assert update_link(row, label, f"{field}_id", getattr(own, target).pk) == 1


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_bulk_updating_a_link_to_another_shops_row_is_refused_and_changes_nothing(
    own, foreign, label, field, target
):
    row = saved_row(own, label, field, target)
    setattr(row, field, getattr(foreign, target))

    with pytest.raises(CrossShopAccess):
        model_class(label).objects.bulk_update([row], [field])

    assert link_of(row, field) == getattr(own, target).pk


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_bulk_updating_a_link_to_another_shops_row_by_id_only_is_refused_and_changes_nothing(
    own, foreign, label, field, target
):
    row = saved_row(own, label, field, target)
    setattr(row, f"{field}_id", getattr(foreign, target).pk)

    with pytest.raises(CrossShopAccess):
        model_class(label).objects.bulk_update([row], [field])

    assert link_of(row, field) == getattr(own, target).pk


@pytest.mark.parametrize(("label", "field", "target"), LINKS, ids=ids(LINKS))
def test_bulk_updating_a_link_to_the_same_shops_row_works(own, label, field, target):
    row = saved_row(own, label, field, target)
    setattr(row, field, getattr(own, target))

    assert model_class(label).objects.bulk_update([row], [field]) == 1


def test_one_bad_link_in_a_bulk_update_means_no_row_is_written(own, foreign):
    Appointment = model_class("booking.Appointment")
    good = saved_row(own, "booking.Appointment", "service", "skin_fade")
    bad = Appointment(**row_kwargs("booking.Appointment", own, "service", own.skin_fade))
    bad.starts_at = START + datetime.timedelta(hours=3)
    bad.ends_at = END + datetime.timedelta(hours=3)
    bad.save()
    good.price = "11.00"
    bad.service = foreign.skin_fade

    with pytest.raises(CrossShopAccess):
        Appointment.objects.bulk_update([good, bad], ["price", "service"])

    good.refresh_from_db()
    assert str(good.price) == "25.00"
