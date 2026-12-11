"""Mock VAHAN-style vehicle catalog.

Stand-in for a real vehicle registry / pricing API. The interface (lookup by free-text
name, returns make/model/cc/fuel/ex-showroom price) is what a production API would
expose, so it can be swapped later. Prices are indicative base-variant ex-showroom (INR).
"""

import difflib
import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Vehicle:
    make: str
    model: str
    engine_cc: int
    fuel: str
    body: str
    ex_showroom_price: int

    @property
    def name(self) -> str:
        return f"{self.make} {self.model}"

    def to_dict(self) -> dict:
        return {**asdict(self), "name": self.name}


CATALOG: list[Vehicle] = [
    Vehicle("Maruti Suzuki", "Swift", 1197, "Petrol", "Hatchback", 650_000),
    Vehicle("Maruti Suzuki", "Baleno", 1197, "Petrol", "Hatchback", 670_000),
    Vehicle("Maruti Suzuki", "Alto K10", 998, "Petrol", "Hatchback", 400_000),
    Vehicle("Maruti Suzuki", "Wagon R", 998, "Petrol", "Hatchback", 555_000),
    Vehicle("Maruti Suzuki", "Dzire", 1197, "Petrol", "Sedan", 680_000),
    Vehicle("Maruti Suzuki", "Brezza", 1462, "Petrol", "SUV", 840_000),
    Vehicle("Maruti Suzuki", "Ertiga", 1462, "Petrol", "MUV", 870_000),
    Vehicle("Hyundai", "Grand i10 Nios", 1197, "Petrol", "Hatchback", 590_000),
    Vehicle("Hyundai", "i20", 1197, "Petrol", "Hatchback", 705_000),
    Vehicle("Hyundai", "Venue", 1197, "Petrol", "SUV", 795_000),
    Vehicle("Hyundai", "Creta", 1497, "Petrol", "SUV", 1_100_000),
    Vehicle("Hyundai", "Verna", 1497, "Petrol", "Sedan", 1_100_000),
    Vehicle("Tata", "Tiago", 1199, "Petrol", "Hatchback", 500_000),
    Vehicle("Tata", "Punch", 1199, "Petrol", "SUV", 610_000),
    Vehicle("Tata", "Nexon", 1199, "Petrol", "SUV", 800_000),
    Vehicle("Tata", "Harrier", 1956, "Diesel", "SUV", 1_500_000),
    Vehicle("Mahindra", "XUV 3XO", 1197, "Petrol", "SUV", 790_000),
    Vehicle("Mahindra", "Scorpio N", 1997, "Petrol", "SUV", 1_385_000),
    Vehicle("Mahindra", "Thar", 1497, "Diesel", "SUV", 1_150_000),
    Vehicle("Mahindra", "XUV700", 1999, "Petrol", "SUV", 1_400_000),
    Vehicle("Kia", "Sonet", 1197, "Petrol", "SUV", 800_000),
    Vehicle("Kia", "Seltos", 1497, "Petrol", "SUV", 1_100_000),
    Vehicle("Honda", "City", 1498, "Petrol", "Sedan", 1_200_000),
    Vehicle("Honda", "Amaze", 1199, "Petrol", "Sedan", 720_000),
    Vehicle("Toyota", "Innova Crysta", 2393, "Diesel", "MUV", 1_999_000),
    Vehicle("Toyota", "Fortuner", 2694, "Petrol", "SUV", 3_340_000),
    Vehicle("Toyota", "Glanza", 1197, "Petrol", "Hatchback", 686_000),
]

# Common short names people type -> catalog model name.
MODEL_ALIASES = {
    "i10": "Grand i10 Nios",
    "wagonr": "Wagon R",
    "alto": "Alto K10",
    "innova": "Innova Crysta",
    "scorpio": "Scorpio N",
    "xuv300": "XUV 3XO",
    "xuv 700": "XUV700",
}


def _normalize(text: str) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def _contains(haystack: str, needle: str) -> bool:
    return re.search(rf"\b{re.escape(_normalize(needle))}\b", haystack) is not None


def lookup_vehicle(query: str) -> Vehicle | None:
    """Find the best catalog match for free text like 'maruti swift' or 'Creta'."""
    q = _normalize(query)
    if not q:
        return None
    by_model = {v.model: v for v in CATALOG}

    # 1) Model name appears in the query ("2 year old maruti swift vxi").
    #    Longest names first so "Alto K10" wins over a bare "Alto" alias.
    for v in sorted(CATALOG, key=lambda v: len(v.model), reverse=True):
        if _contains(q, v.model):
            return v
    for alias, model in MODEL_ALIASES.items():
        if _contains(q, alias):
            return by_model[model]

    # 2) Fuzzy match on full name, then on model alone (typos: "cretaa", "nexn").
    names = {_normalize(v.name): v for v in CATALOG}
    models = {_normalize(v.model): v for v in CATALOG}
    for pool in (names, models):
        hit = difflib.get_close_matches(q, list(pool), n=1, cutoff=0.75)
        if hit:
            return pool[hit[0]]
    for token in q.split():
        hit = difflib.get_close_matches(token, list(models), n=1, cutoff=0.8)
        if hit:
            return models[hit[0]]
    return None


def list_models() -> list[str]:
    return [v.name for v in CATALOG]
