"""Map a city name or PIN code to a motor insurance risk zone.

Zone A = the metro cities from the former India Motor Tariff (higher OD rate),
Zone B = rest of India.
"""

import re

ZONE_A_CITIES = {
    "delhi": "New Delhi",
    "new delhi": "New Delhi",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "kolkata": "Kolkata",
    "calcutta": "Kolkata",
    "chennai": "Chennai",
    "madras": "Chennai",
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "hyderabad": "Hyderabad",
    "ahmedabad": "Ahmedabad",
    "pune": "Pune",
}

# First three digits of the PIN code for the Zone A cities.
ZONE_A_PIN_PREFIXES = {
    "110": "New Delhi",
    "400": "Mumbai",
    "700": "Kolkata",
    "600": "Chennai",
    "560": "Bengaluru",
    "500": "Hyderabad",
    "380": "Ahmedabad",
    "411": "Pune",
}


def zone_for_location(location: str) -> dict:
    text = location.strip().lower()
    pin = re.search(r"\b(\d{6})\b", text)
    if pin:
        city = ZONE_A_PIN_PREFIXES.get(pin.group(1)[:3])
        return {"zone": "A" if city else "B", "city": city, "matched": f"PIN {pin.group(1)}"}
    for name, city in ZONE_A_CITIES.items():
        if re.search(rf"\b{re.escape(name)}\b", text):
            return {"zone": "A", "city": city, "matched": name}
    return {"zone": "B", "city": None, "matched": location.strip()}
