"""Unit tests for the explainable donor-matching rules.

These tests are deliberately database-free: the scoring, eligibility and
ranking functions are pure, so they can be checked without MySQL.
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.lookup import CITIES
from app.services.matching import (
    COOLDOWN_DAYS,
    compatible_donor_groups,
    eligibility,
    haversine_km,
    is_compatible,
    rank_candidates,
    score_donor,
)

TODAY = date(2026, 6, 15)


def make_request(**overrides) -> dict:
    request = {
        "id": 1,
        "requester_id": 99,
        "blood_group": "O+",
        "city": "Bengaluru",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "status": "matching",
    }
    request.update(overrides)
    return request


def make_donor(**overrides) -> dict:
    donor = {
        "id": 10,
        "user_id": 10,
        "name": "Test Donor",
        "blood_group": "O+",
        "city": "Bengaluru",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "availability": 1,
        "is_active": 1,
        "last_donation_date": None,
        "total_donations": 0,
        "accepted_count": 0,
        "responded_count": 0,
        "recent_asks": 0,
    }
    donor.update(overrides)
    return donor


@pytest.mark.parametrize(
    ("recipient", "expected"),
    [
        ("O-", {"O-"}),
        ("O+", {"O-", "O+"}),
        ("A-", {"O-", "A-"}),
        ("A+", {"O-", "O+", "A-", "A+"}),
        ("B-", {"O-", "B-"}),
        ("B+", {"O-", "O+", "B-", "B+"}),
        ("AB-", {"O-", "A-", "B-", "AB-"}),
        ("AB+", {"O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"}),
    ],
)
def test_compatible_donor_groups(recipient, expected):
    assert compatible_donor_groups(recipient) == expected
    assert all(is_compatible(group, recipient) for group in expected)


def test_incompatible_groups_are_rejected():
    assert not is_compatible("A+", "O-")
    assert not is_compatible("B+", "A+")
    assert score_donor(make_request(blood_group="O-"), make_donor(blood_group="A+")) is None


def test_eligibility_never_donated():
    result = eligibility(None, TODAY)
    assert result["eligible"] is True
    assert result["next_eligible"] is None
    assert result["days_remaining"] == 0


@pytest.mark.parametrize(
    ("days_ago", "eligible", "remaining"),
    [
        (0, False, COOLDOWN_DAYS),
        (1, False, COOLDOWN_DAYS - 1),
        (COOLDOWN_DAYS - 1, False, 1),
        (COOLDOWN_DAYS, True, 0),
        (COOLDOWN_DAYS + 1, True, 0),
        (400, True, 0),
    ],
)
def test_eligibility_boundaries(days_ago, eligible, remaining):
    last = TODAY - timedelta(days=days_ago)
    result = eligibility(last, TODAY)
    assert result["eligible"] is eligible
    assert result["days_remaining"] == remaining
    if eligible:
        assert result["next_eligible"] is None
    else:
        assert result["next_eligible"] == last + timedelta(days=COOLDOWN_DAYS)


def test_eligibility_accepts_iso_strings():
    assert eligibility("2026-03-17", TODAY)["eligible"] is True
    assert eligibility("2026-06-01", TODAY)["eligible"] is False


def test_haversine_known_distance():
    bengaluru, mysuru = CITIES["Bengaluru"], CITIES["Mysuru"]
    distance = haversine_km(
        bengaluru["lat"], bengaluru["lng"], mysuru["lat"], mysuru["lng"]
    )
    assert distance == pytest.approx(128, abs=15)
    assert haversine_km(None, 77.0, 12.0, 77.0) is None


def test_exact_match_scores_higher_than_compatible():
    request = make_request(blood_group="O+", city="Bengaluru")
    exact = score_donor(request, make_donor(blood_group="O+"), TODAY)
    compatible = score_donor(request, make_donor(blood_group="O-"), TODAY)
    assert exact is not None and compatible is not None
    assert exact["score"] > compatible["score"]
    assert exact["breakdown"][0]["points"] == 40
    assert compatible["breakdown"][0]["points"] == 32


def test_weighted_score_at_same_location():
    request = make_request()
    donor = make_donor()
    result = score_donor(request, donor, TODAY)
    # 40 compatibility + 20 eligibility + 10 availability + 3 new-donor
    # reliability + 15 full proximity = 88.
    assert result["score"] == 88.0
    assert result["distance_km"] == 0.0
    assert [item["key"] for item in result["breakdown"]] == [
        "compatibility",
        "eligibility",
        "availability",
        "reliability",
        "proximity",
    ]


def test_recent_asks_apply_penalty():
    request = make_request(blood_group="A+")
    donor = make_donor(blood_group="A+", recent_asks=2)
    result = score_donor(request, donor, TODAY)
    penalty = next(item for item in result["breakdown"] if item["key"] == "recent_penalty")
    assert penalty["points"] == -3.0
    assert result["score"] == 85.0


def test_proximity_falls_to_zero_at_sixty_km():
    request = make_request(latitude=12.9716, longitude=77.5946)
    far = make_donor(latitude=12.9716 + (60 / 111.0), longitude=77.5946)
    result = score_donor(request, far, TODAY)
    assert result["distance_km"] == pytest.approx(60, abs=0.5)
    assert result["breakdown"][-1]["points"] == 0.0


def test_rank_skips_unavailable_ineligible_requester_and_inactive():
    request = make_request()
    candidates = [
        make_donor(id=1, user_id=1, name="Available", availability=1),
        make_donor(id=2, user_id=2, name="Paused", availability=0),
        make_donor(id=3, user_id=3, name="Cooling", last_donation_date=TODAY),
        make_donor(id=4, user_id=99, name="Requester"),
        make_donor(id=5, user_id=5, name="Inactive", is_active=0),
        make_donor(id=6, user_id=6, name="Incompatible", blood_group="A+"),
    ]
    ranked = rank_candidates(request, candidates, today=TODAY)
    assert [donor["name"] for donor in ranked] == ["Available"]


def test_rank_orders_by_score_then_distance():
    request = make_request(blood_group="O+")
    near_exact = make_donor(id=1, name="Near exact", latitude=12.9716, longitude=77.5946)
    far_exact = make_donor(id=2, name="Far exact", latitude=13.20, longitude=77.5946)
    near_compatible = make_donor(
        id=3, name="Near compatible", blood_group="O-", latitude=12.9716, longitude=77.5946
    )
    ranked = rank_candidates(
        request, [far_exact, near_compatible, near_exact], today=TODAY
    )
    assert [donor["name"] for donor in ranked] == ["Near exact", "Far exact", "Near compatible"]
    assert ranked[0]["score"] > ranked[1]["score"] > ranked[2]["score"]


def test_rank_respects_limit():
    request = make_request()
    candidates = [make_donor(id=i, user_id=i, name=f"Donor {i}") for i in range(1, 8)]
    assert len(rank_candidates(request, candidates, limit=3, today=TODAY)) == 3


def test_include_ineligible_keeps_cooldown_donor():
    request = make_request()
    donor = make_donor(last_donation_date=TODAY)
    assert rank_candidates(request, [donor], today=TODAY) == []
    relaxed = rank_candidates(request, [donor], include_ineligible=True, today=TODAY)
    assert len(relaxed) == 1
    assert relaxed[0]["eligible"] is False
