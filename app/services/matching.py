"""Smart donor matching.

The score is deliberately simple and explainable:

    Blood-group fit        40
    Eligibility (90 days)  20
    Availability           10
    Donation reliability   15
    Distance               15
    Recent-ask penalty     -6 max

Only verified, available and eligible donors in the request's city are
notified. Donors in the 90-day cooldown, donors already asked about this
request, and the requester’s own donor profile are excluded before ranking.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from math import asin, cos, radians, sin, sqrt

from flask import current_app

from ..db import query

COOLDOWN_DAYS = 90
MAX_SEARCH_DISTANCE_KM = 60.0

# Recipient group -> donor groups that can safely give red cells.
COMPATIBLE_DONORS = {
    "O-": {"O-"},
    "O+": {"O-", "O+"},
    "A-": {"O-", "A-"},
    "A+": {"O-", "O+", "A-", "A+"},
    "B-": {"O-", "B-"},
    "B+": {"O-", "O+", "B-", "B+"},
    "AB-": {"O-", "A-", "B-", "AB-"},
    "AB+": {"O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"},
}

WEIGHTS = {
    "compatibility": 40,
    "eligibility": 20,
    "availability": 10,
    "reliability": 15,
    "proximity": 15,
    "recent_penalty": 6,
}


def compatible_donor_groups(recipient_group: str) -> set[str]:
    return COMPATIBLE_DONORS.get((recipient_group or "").upper(), set())


def is_compatible(donor_group: str, recipient_group: str) -> bool:
    return (donor_group or "").upper() in compatible_donor_groups(recipient_group)


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return None


def eligibility(last_donation_date, today: date | None = None) -> dict:
    """Return eligibility against the 90-day whole-blood cooldown."""
    today = today or date.today()
    donated = _as_date(last_donation_date)
    if not donated:
        return {
            "eligible": True,
            "next_eligible": None,
            "days_remaining": 0,
            "last_donation_date": None,
        }
    next_eligible = donated + timedelta(days=COOLDOWN_DAYS)
    remaining = (next_eligible - today).days
    return {
        "eligible": remaining <= 0,
        "next_eligible": next_eligible if remaining > 0 else None,
        "days_remaining": max(remaining, 0),
        "last_donation_date": donated,
    }


def haversine_km(lat1, lng1, lat2, lng2) -> float | None:
    try:
        lat1, lng1, lat2, lng2 = map(float, (lat1, lng1, lat2, lng2))
    except (TypeError, ValueError):
        return None
    radius = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return round(2 * radius * asin(sqrt(a)), 1)


def _proximity_points(distance_km: float | None) -> float:
    if distance_km is None:
        return 0.0
    if distance_km >= MAX_SEARCH_DISTANCE_KM:
        return 0.0
    return WEIGHTS["proximity"] * (1 - distance_km / MAX_SEARCH_DISTANCE_KM)


def _reliability_points(total_donations: int, accepted: int, responded: int) -> tuple[float, str]:
    donation_score = min(int(total_donations or 0), 8) / 8 * 9
    if responded:
        ratio = max(0.0, min(1.0, accepted / responded))
        response_score = ratio * 6
        note = f"{int(total_donations or 0)} donations · {round(ratio * 100)}% response"
    else:
        response_score = 3
        note = f"{int(total_donations or 0)} donations · new to the registry"
    return donation_score + response_score, note


def score_donor(request: dict, donor: dict, today: date | None = None) -> dict | None:
    """Score one donor for one request. Returns None when incompatible."""
    recipient = (request.get("blood_group") or "").upper()
    donor_group = (donor.get("blood_group") or "").upper()
    if not is_compatible(donor_group, recipient):
        return None

    today = today or date.today()
    exact = donor_group == recipient
    compatibility = WEIGHTS["compatibility"] if exact else 32.0

    elig = eligibility(donor.get("last_donation_date"), today)
    eligibility_points = WEIGHTS["eligibility"] if elig["eligible"] else 0.0
    available = bool(donor.get("availability", 1))
    availability_points = WEIGHTS["availability"] if available else 0.0

    reliability, reliability_note = _reliability_points(
        donor.get("total_donations", 0),
        int(donor.get("accepted_count", 0) or 0),
        int(donor.get("responded_count", 0) or 0),
    )

    distance = haversine_km(
        request.get("latitude"),
        request.get("longitude"),
        donor.get("latitude"),
        donor.get("longitude"),
    )
    proximity = _proximity_points(distance)

    recent_asks = int(donor.get("recent_asks", 0) or 0)
    penalty = min(recent_asks, 4) * 1.5

    total = max(0.0, min(100.0, compatibility + eligibility_points + availability_points + reliability + proximity - penalty))

    breakdown = [
        {
            "key": "compatibility",
            "label": "Blood group",
            "points": round(compatibility, 1),
            "max": WEIGHTS["compatibility"],
            "note": "Exact match" if exact else f"{donor_group} can give to {recipient}",
        },
        {
            "key": "eligibility",
            "label": "Eligibility",
            "points": round(eligibility_points, 1),
            "max": WEIGHTS["eligibility"],
            "note": "Past the 90-day cooldown"
            if elig["eligible"]
            else f"Eligible from {elig['next_eligible']:%d %b}",
        },
        {
            "key": "availability",
            "label": "Availability",
            "points": round(availability_points, 1),
            "max": WEIGHTS["availability"],
            "note": "Available this week" if available else "Marked unavailable",
        },
        {
            "key": "reliability",
            "label": "Track record",
            "points": round(reliability, 1),
            "max": WEIGHTS["reliability"],
            "note": reliability_note,
        },
        {
            "key": "proximity",
            "label": "Distance",
            "points": round(proximity, 1),
            "max": WEIGHTS["proximity"],
            "note": f"{distance:.1f} km away" if distance is not None else "Distance not available",
        },
    ]
    if penalty:
        breakdown.append(
            {
                "key": "recent_penalty",
                "label": "Asked recently",
                "points": -round(penalty, 1),
                "max": 0,
                "note": f"{recent_asks} recent ask{'s' if recent_asks != 1 else ''}",
            }
        )

    return {
        "score": round(total, 1),
        "distance_km": distance,
        "exact": exact,
        "eligible": elig["eligible"],
        "availability": available,
        "eligible_from": elig["next_eligible"],
        "breakdown": breakdown,
    }


def rank_candidates(
    request: dict,
    candidates: list[dict],
    limit: int | None = None,
    include_ineligible: bool = False,
    today: date | None = None,
) -> list[dict]:
    """Rank candidate donors in memory. Used by the DB path and the tests."""
    requester_id = request.get("requester_id")
    scored = []
    for donor in candidates:
        if requester_id and donor.get("user_id") == requester_id:
            continue
        if not donor.get("is_active", 1):
            continue
        if not include_ineligible:
            if not donor.get("availability", 1):
                continue
            elig = eligibility(donor.get("last_donation_date"), today)
            if not elig["eligible"]:
                continue
        result = score_donor(request, donor, today)
        if not result:
            continue
        if not include_ineligible and not (result["eligible"] and result["availability"]):
            continue
        scored.append({**donor, **result})

    scored.sort(
        key=lambda d: (
            -d["score"],
            d["distance_km"] if d["distance_km"] is not None else 9999,
            -int(d.get("total_donations", 0) or 0),
            (d.get("name") or "").lower(),
        )
    )
    if limit:
        return scored[:limit]
    return scored


def find_candidates(request: dict, conn=None) -> list[dict]:
    groups = sorted(compatible_donor_groups(request["blood_group"]))
    if not groups:
        return []
    placeholders = ", ".join(["%s"] * len(groups))
    since = datetime.now() - timedelta(days=30)
    sql = f"""
        SELECT d.id, d.user_id, d.blood_group, d.city, d.area, d.latitude, d.longitude,
               d.availability, d.last_donation_date, d.total_donations, d.phone,
               u.name, u.email, u.phone AS user_phone, u.is_active,
               COALESCE(hist.accepted_count, 0) AS accepted_count,
               COALESCE(hist.responded_count, 0) AS responded_count,
               COALESCE(asks.recent_asks, 0) AS recent_asks
        FROM donors d
        JOIN users u ON u.id = d.user_id
        LEFT JOIN (
            SELECT donor_id,
                   SUM(status IN ('accepted','donated')) AS accepted_count,
                   COUNT(*) AS responded_count
            FROM request_matches
            WHERE status IN ('accepted','declined','donated')
            GROUP BY donor_id
        ) hist ON hist.donor_id = d.id
        LEFT JOIN (
            SELECT donor_id, COUNT(*) AS recent_asks
            FROM request_matches
            WHERE status IN ('notified','accepted') AND notified_at >= %s
            GROUP BY donor_id
        ) asks ON asks.donor_id = d.id
        WHERE u.is_active = 1
          AND d.verified = 1
          AND d.blood_group IN ({placeholders})
          AND d.city = %s
          AND d.id NOT IN (
              SELECT donor_id FROM request_matches WHERE request_id = %s
          )
    """
    params = [since, *groups, request["city"], request["id"]]
    rows = query(sql, tuple(params))
    return rows


def create_matches(request_id: int, limit: int | None = None, notify: bool = True) -> dict:
    """Rank and persist matches for a verified request; notify new donors."""
    request = query(
        "SELECT * FROM blood_requests WHERE id = %s",
        (request_id,),
        one=True,
    )
    if not request:
        return {"count": 0, "matches": [], "request": None}

    cfg_limit = limit or current_app.config.get("MATCH_LIMIT", 5)
    candidates = find_candidates(request)
    ranked = rank_candidates(request, candidates, limit=cfg_limit)
    if not ranked:
        return {"count": 0, "matches": [], "request": request}

    from .notifications import get_notification_service

    service = get_notification_service()
    created = []
    for donor in ranked:
        existing = query(
            "SELECT id FROM request_matches WHERE request_id = %s AND donor_id = %s",
            (request_id, donor["id"]),
            one=True,
        )
        if existing:
            continue
        try:
            from ..db import execute

            match_id = execute(
                "INSERT INTO request_matches (request_id, donor_id, status, score, distance_km) "
                "VALUES (%s, %s, 'notified', %s, %s)",
                (request_id, donor["id"], donor["score"], donor["distance_km"]),
            )
        except Exception:  # duplicate under a race — skip quietly
            current_app.logger.exception("Could not create match for donor %s", donor["id"])
            continue
        donor["match_id"] = match_id
        created.append(donor)
        if notify:
            try:
                service.notify_donor_match(donor, request)
            except Exception:
                current_app.logger.exception("Notification failed for donor %s", donor["id"])

    if created:
        from ..db import execute

        execute(
            "UPDATE blood_requests SET status = 'matching' "
            "WHERE id = %s AND status IN ('verified','matching')",
            (request_id,),
        )
    return {"count": len(created), "matches": ranked, "created": created, "request": request}
