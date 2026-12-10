"""Shared reference data: cities, hospitals and their coordinates.

This is deliberately small and hand-checked. If a hospital is not in the
lookup we fall back to the city centre (and say so in the UI) rather than
inventing a location.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")

URGENCIES = {
    "critical": {
        "label": "Critical",
        "hint": "Transfusion is needed within hours.",
        "order": 1,
    },
    "urgent": {
        "label": "Urgent",
        "hint": "Needed in the next 24–48 hours.",
        "order": 2,
    },
    "planned": {
        "label": "Planned",
        "hint": "Scheduled surgery or ongoing treatment.",
        "order": 3,
    },
}

STATUSES = {
    "pending": "Awaiting verification",
    "verified": "Verified",
    "matching": "Donors notified",
    "fulfilled": "Fulfilled",
    "cancelled": "Cancelled",
    "rejected": "Not accepted",
}

OPEN_STATUSES = ("pending", "verified", "matching")

CITIES = {
    "Bengaluru": {"lat": 12.9716, "lng": 77.5946},
    "Mysuru": {"lat": 12.2958, "lng": 76.6394},
    "Hyderabad": {"lat": 17.3850, "lng": 78.4867},
    "Chennai": {"lat": 13.0827, "lng": 80.2707},
    "Mumbai": {"lat": 19.0760, "lng": 72.8777},
    "Delhi": {"lat": 28.6139, "lng": 77.2090},
}

HOSPITALS = {
    "Bengaluru": [
        {"name": "St. John's Medical College Hospital", "lat": 12.9299, "lng": 77.6216},
        {"name": "Manipal Hospital, Old Airport Road", "lat": 12.9583, "lng": 77.6490},
        {"name": "Victoria Hospital", "lat": 12.9611, "lng": 77.5717},
        {"name": "Fortis Hospital, Bannerghatta Road", "lat": 12.8900, "lng": 77.5970},
        {"name": "Apollo Hospital, Jayanagar", "lat": 12.9250, "lng": 77.5838},
        {"name": "Bowring & Lady Curzon Hospital", "lat": 12.9830, "lng": 77.6030},
    ],
    "Mysuru": [
        {"name": "JSS Hospital", "lat": 12.3100, "lng": 76.6500},
        {"name": "Manipal Hospital, Mysuru", "lat": 12.3180, "lng": 76.6120},
        {"name": "Narayana Multispeciality Hospital", "lat": 12.3230, "lng": 76.6800},
        {"name": "K.R. Hospital", "lat": 12.3070, "lng": 76.6530},
    ],
    "Hyderabad": [
        {"name": "Osmania General Hospital", "lat": 17.3710, "lng": 78.4740},
        {"name": "NIMS, Punjagutta", "lat": 17.4230, "lng": 78.4490},
        {"name": "Apollo Hospital, Jubilee Hills", "lat": 17.4230, "lng": 78.4110},
        {"name": "KIMS Hospital, Secunderabad", "lat": 17.4350, "lng": 78.5020},
        {"name": "Gandhi Hospital", "lat": 17.4240, "lng": 78.5030},
    ],
    "Chennai": [
        {"name": "Apollo Hospital, Greams Road", "lat": 13.0600, "lng": 80.2500},
        {"name": "Stanley Medical College Hospital", "lat": 13.1080, "lng": 80.2860},
        {"name": "MIOT International", "lat": 13.0230, "lng": 80.1780},
        {"name": "Rajiv Gandhi Government General Hospital", "lat": 13.0800, "lng": 80.2770},
        {"name": "Kauvery Hospital, Alwarpet", "lat": 13.0330, "lng": 80.2520},
    ],
    "Mumbai": [
        {"name": "KEM Hospital, Parel", "lat": 19.0040, "lng": 72.8420},
        {"name": "Lilavati Hospital, Bandra", "lat": 19.0510, "lng": 72.8360},
        {"name": "Hinduja Hospital, Mahim", "lat": 19.0560, "lng": 72.8300},
        {"name": "Sion Hospital", "lat": 19.0430, "lng": 72.8620},
        {"name": "Tata Memorial Hospital", "lat": 19.0040, "lng": 72.8430},
    ],
    "Delhi": [
        {"name": "AIIMS, Ansari Nagar", "lat": 28.5670, "lng": 77.2080},
        {"name": "Safdarjung Hospital", "lat": 28.5680, "lng": 77.2060},
        {"name": "Max Super Speciality, Saket", "lat": 28.5270, "lng": 77.2100},
        {"name": "Lok Nayak Hospital", "lat": 28.6400, "lng": 77.2350},
        {"name": "Sir Ganga Ram Hospital", "lat": 28.6380, "lng": 77.1890},
    ],
}


@dataclass(frozen=True)
class Location:
    latitude: float | None
    longitude: float | None
    source: str
    matched_hospital: str | None = None


def resolve_location(city: str, hospital_name: str) -> Location:
    """Resolve a hospital name to coordinates with a city-centre fallback."""
    hospital_name = (hospital_name or "").strip()
    for hospital in HOSPITALS.get(city, []):
        if hospital["name"].casefold() == hospital_name.casefold():
            return Location(hospital["lat"], hospital["lng"], "hospital", hospital["name"])

    city_row = CITIES.get(city)
    if city_row:
        return Location(city_row["lat"], city_row["lng"], "city")

    # Unknown city: no coordinates. Matching still works on blood group,
    # availability and reliability, but proximity is shown as unavailable.
    return Location(None, None, "manual")


def donor_coordinates(city: str, area: str = "") -> tuple[float | None, float | None]:
    """Place a donor near their city centre, deterministically by locality.

    Donors do not share live GPS; this small offset keeps distances honest
    without pretending to be precise to the metre.
    """
    row = CITIES.get(city)
    if not row:
        return None, None
    seed = f"{city}|{(area or '').strip().lower()}".encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    # Offsets of roughly 0–6 km, stable between requests.
    lat_offset = ((digest[0] / 255) - 0.5) * 0.09
    lng_offset = ((digest[1] / 255) - 0.5) * 0.09
    return round(row["lat"] + lat_offset, 6), round(row["lng"] + lng_offset, 6)


def hospital_names_for(city: str) -> list[str]:
    return [h["name"] for h in HOSPITALS.get(city, [])]
