"""Admin statistics, filtered reports and CSV data."""
from __future__ import annotations

from datetime import datetime

from ..db import query
from ..lookup import BLOOD_GROUPS, CITIES, OPEN_STATUSES, STATUSES, URGENCIES
from ..validators import parse_date

ELIGIBLE_SQL = "(d.last_donation_date IS NULL OR d.last_donation_date <= DATE_SUB(CURDATE(), INTERVAL 90 DAY))"


def parse_filters(args) -> dict:
    def pick(key, allowed):
        value = (args.get(key) or "").strip()
        return value if value in allowed else ""

    date_from = parse_date(args.get("from"))
    date_to = parse_date(args.get("to"))
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from
    return {
        "city": pick("city", CITIES),
        "blood_group": pick("blood_group", BLOOD_GROUPS),
        "status": pick("status", STATUSES),
        "urgency": pick("urgency", URGENCIES),
        "date_from": date_from,
        "date_to": date_to,
        "q": (args.get("q") or "").strip()[:100],
    }


def where_clause(filters: dict, alias: str = "r") -> tuple[str, list]:
    clauses, params = [], []
    if filters.get("city"):
        clauses.append(f"{alias}.city = %s")
        params.append(filters["city"])
    if filters.get("blood_group"):
        clauses.append(f"{alias}.blood_group = %s")
        params.append(filters["blood_group"])
    if filters.get("status"):
        clauses.append(f"{alias}.status = %s")
        params.append(filters["status"])
    if filters.get("urgency"):
        clauses.append(f"{alias}.urgency = %s")
        params.append(filters["urgency"])
    if filters.get("date_from"):
        clauses.append(f"{alias}.created_at >= %s")
        params.append(filters["date_from"])
    if filters.get("date_to"):
        clauses.append(f"{alias}.created_at < DATE_ADD(%s, INTERVAL 1 DAY)")
        params.append(filters["date_to"])
    return ("WHERE " + " AND ".join(clauses)) if clauses else "", params


def summary(filters: dict) -> dict:
    where, params = where_clause(filters)
    row = query(
        f"""
        SELECT
          COUNT(*) AS total_requests,
          COALESCE(SUM(r.units), 0) AS total_units,
          SUM(r.status = 'fulfilled') AS fulfilled,
          SUM(r.status = 'cancelled') AS cancelled,
          SUM(r.status = 'rejected') AS rejected,
          SUM(r.status IN ('pending','verified','matching')) AS open_requests,
          SUM(r.urgency = 'critical' AND r.status IN ('pending','verified','matching')) AS critical_open,
          COALESCE(SUM(CASE WHEN r.status = 'fulfilled' THEN r.units ELSE 0 END), 0) AS fulfilled_units,
          COALESCE(SUM(CASE WHEN r.status IN ('pending','verified','matching') THEN r.units ELSE 0 END), 0) AS open_units
        FROM blood_requests r {where}
        """,
        tuple(params),
        one=True,
    ) or {}
    for key in ("total_requests", "total_units", "fulfilled", "cancelled", "rejected",
                "open_requests", "critical_open", "fulfilled_units", "open_units"):
        row[key] = int(row.get(key) or 0)
    closed = row["fulfilled"] + row["cancelled"] + row["rejected"]
    row["fulfilment_rate"] = round(row["fulfilled"] / closed * 100, 1) if closed else 0.0
    return row


def registry_counts() -> dict:
    row = query(
        f"""
        SELECT
          (SELECT COUNT(*) FROM donors d WHERE d.verified = 1) AS verified_donors,
          (SELECT COUNT(*) FROM donors d
             JOIN users u ON u.id = d.user_id
             WHERE d.verified = 1 AND d.availability = 1 AND u.is_active = 1
               AND {ELIGIBLE_SQL}) AS active_donors,
          (SELECT COUNT(*) FROM donors) AS total_donors,
          (SELECT COUNT(DISTINCT city) FROM donors WHERE verified = 1) AS cities_covered,
          (SELECT COUNT(*) FROM blood_requests WHERE status = 'pending') AS pending_requests
        """,
        one=True,
    ) or {}
    return {k: int(v or 0) for k, v in row.items()}


def dashboard_stats() -> dict:
    stats = summary({})
    stats.update(registry_counts())
    return stats


def group_rows(filters: dict) -> list[dict]:
    where, params = where_clause(filters)
    demand = query(
        f"""
        SELECT r.blood_group,
               COUNT(*) AS request_count,
               COALESCE(SUM(r.units), 0) AS units,
               COALESCE(SUM(CASE WHEN r.status IN ('pending','verified','matching') THEN r.units ELSE 0 END), 0) AS open_units,
               COALESCE(SUM(CASE WHEN r.status = 'fulfilled' THEN r.units ELSE 0 END), 0) AS fulfilled_units
        FROM blood_requests r {where}
        GROUP BY r.blood_group
        """,
        tuple(params),
    )
    supply = query(
        f"""
        SELECT d.blood_group, COUNT(*) AS donors
        FROM donors d
        JOIN users u ON u.id = d.user_id
        WHERE d.verified = 1 AND d.availability = 1 AND u.is_active = 1 AND {ELIGIBLE_SQL}
        GROUP BY d.blood_group
        """
    )
    demand_map = {row["blood_group"]: row for row in demand}
    supply_map = {row["blood_group"]: int(row["donors"]) for row in supply}
    rows = []
    for group in BLOOD_GROUPS:
        d = demand_map.get(group, {})
        rows.append(
            {
                "blood_group": group,
                "request_count": int(d.get("request_count") or 0),
                "units": int(d.get("units") or 0),
                "open_units": int(d.get("open_units") or 0),
                "fulfilled_units": int(d.get("fulfilled_units") or 0),
                "donors": supply_map.get(group, 0),
            }
        )
    return rows


def city_rows(filters: dict) -> list[dict]:
    where, params = where_clause(filters)
    demand = query(
        f"""
        SELECT r.city, COUNT(*) AS requests,
               COALESCE(SUM(CASE WHEN r.status IN ('pending','verified','matching') THEN 1 ELSE 0 END), 0) AS open_requests,
               COALESCE(SUM(CASE WHEN r.status = 'fulfilled' THEN 1 ELSE 0 END), 0) AS fulfilled
        FROM blood_requests r {where}
        GROUP BY r.city
        """,
        tuple(params),
    )
    supply = query(
        f"""
        SELECT d.city, COUNT(*) AS donors
        FROM donors d JOIN users u ON u.id = d.user_id
        WHERE d.verified = 1 AND d.availability = 1 AND u.is_active = 1 AND {ELIGIBLE_SQL}
        GROUP BY d.city
        """
    )
    demand_map = {row["city"]: row for row in demand}
    supply_map = {row["city"]: int(row["donors"]) for row in supply}
    names = list(CITIES.keys())
    for name in list(demand_map) + list(supply_map):
        if name not in names:
            names.append(name)
    rows = []
    for city in names:
        d = demand_map.get(city, {})
        rows.append(
            {
                "city": city,
                "requests": int(d.get("requests") or 0),
                "open_requests": int(d.get("open_requests") or 0),
                "fulfilled": int(d.get("fulfilled") or 0),
                "donors": supply_map.get(city, 0),
            }
        )
    rows.sort(key=lambda r: (-r["open_requests"], -r["donors"], r["city"]))
    return rows


def monthly_rows(filters: dict) -> list[dict]:
    where, params = where_clause(filters)
    rows = query(
        f"""
        SELECT CONCAT(YEAR(r.created_at), '-', LPAD(MONTH(r.created_at), 2, '0')) AS month,
               COUNT(*) AS requests,
               SUM(r.status = 'fulfilled') AS fulfilled
        FROM blood_requests r {where}
        GROUP BY CONCAT(YEAR(r.created_at), '-', LPAD(MONTH(r.created_at), 2, '0'))
        ORDER BY month ASC
        """,
        tuple(params),
    )
    for row in rows:
        row["requests"] = int(row["requests"] or 0)
        row["fulfilled"] = int(row["fulfilled"] or 0)
        row["rate"] = round(row["fulfilled"] / row["requests"] * 100) if row["requests"] else 0
        try:
            row["label"] = datetime.strptime(row["month"], "%Y-%m").strftime("%b %Y")
        except (TypeError, ValueError):
            row["label"] = row["month"]
    return rows[-12:]


REQUEST_COLUMNS = """
    r.id, r.patient_name, r.blood_group, r.units, r.hospital_name, r.city,
    r.urgency, r.status, r.contact_phone, r.created_at, r.needed_by,
    r.fulfilled_at, u.name AS requester_name, u.email AS requester_email,
    (SELECT COUNT(*) FROM request_matches m
       WHERE m.request_id = r.id AND m.status IN ('accepted','donated')) AS accepted_count,
    (SELECT COUNT(*) FROM request_matches m
       WHERE m.request_id = r.id AND m.status = 'notified') AS notified_count
"""


def request_rows(filters: dict, limit: int = 500) -> list[dict]:
    where, params = where_clause(filters)
    return query(
        f"""
        SELECT {REQUEST_COLUMNS}
        FROM blood_requests r
        JOIN users u ON u.id = r.requester_id
        {where}
        ORDER BY FIELD(r.urgency, 'critical', 'urgent', 'planned'), r.created_at DESC
        LIMIT %s
        """,
        tuple(params + [int(limit)]),
    )


def recent_accepted(limit: int = 6) -> list[dict]:
    return query(
        """
        SELECT m.id, m.responded_at, m.distance_km, m.score,
               r.id AS request_id, r.patient_name, r.blood_group, r.city, r.hospital_name,
               d.blood_group AS donor_group, d.city AS donor_city,
               u.name AS donor_name
        FROM request_matches m
        JOIN blood_requests r ON r.id = m.request_id
        JOIN donors d ON d.id = m.donor_id
        JOIN users u ON u.id = d.user_id
        WHERE m.status IN ('accepted','donated')
        ORDER BY m.responded_at DESC
        LIMIT %s
        """,
        (int(limit),),
    )


def open_queue(limit: int = 8) -> list[dict]:
    return query(
        """
        SELECT r.id, r.patient_name, r.blood_group, r.units, r.hospital_name, r.city,
               r.urgency, r.created_at, u.name AS requester_name
        FROM blood_requests r
        JOIN users u ON u.id = r.requester_id
        WHERE r.status = 'pending'
        ORDER BY FIELD(r.urgency, 'critical', 'urgent', 'planned'), r.created_at ASC
        LIMIT %s
        """,
        (int(limit),),
    )


def audit_rows(limit: int = 120) -> list[dict]:
    return query(
        """
        SELECT a.*, u.name AS actor_name, u.role AS actor_role
        FROM audit_log a
        LEFT JOIN users u ON u.id = a.actor_id
        ORDER BY a.created_at DESC
        LIMIT %s
        """,
        (int(limit),),
    )


def csv_rows(filters: dict) -> list[dict]:
    where, params = where_clause(filters)
    return query(
        f"""
        SELECT r.id, r.created_at, r.patient_name, r.blood_group, r.units,
               r.hospital_name, r.city, r.urgency, r.status, r.contact_phone,
               u.name AS requester_name, u.email AS requester_email, r.fulfilled_at
        FROM blood_requests r
        JOIN users u ON u.id = r.requester_id
        {where}
        ORDER BY r.created_at DESC
        """,
        tuple(params),
    )
