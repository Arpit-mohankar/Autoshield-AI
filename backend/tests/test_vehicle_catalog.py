import pytest

from app.services.vehicle_catalog import lookup_vehicle


@pytest.mark.parametrize(
    ("query", "model"),
    [
        ("Maruti Swift", "Swift"),
        ("2 year old maruti swift vxi", "Swift"),
        ("creta", "Creta"),
        ("Hyundai CRETA SX", "Creta"),
        ("alto", "Alto K10"),
        ("Alto K10", "Alto K10"),
        ("innova", "Innova Crysta"),
        ("cretaa", "Creta"),  # typo
        ("Tata Nexn", "Nexon"),  # typo
        ("XUV 700", "XUV700"),
    ],
)
def test_lookup(query, model):
    v = lookup_vehicle(query)
    assert v is not None and v.model == model


@pytest.mark.parametrize("query", ["", "lamborghini aventador", "my car"])
def test_unknown_returns_none(query):
    assert lookup_vehicle(query) is None


def test_to_dict_includes_name():
    d = lookup_vehicle("swift").to_dict()
    assert d["name"] == "Maruti Suzuki Swift" and d["engine_cc"] == 1197
