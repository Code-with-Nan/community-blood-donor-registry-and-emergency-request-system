"""Donor dashboard, profile, availability and request responses."""
from __future__ import annotations

from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..db import execute, query, transaction
from ..lookup import BLOOD_GROUPS, CITIES, donor_coordinates
from ..security import current_donor, current_user, donor_required, log_audit, safe_next
from ..services.matching import COOLDOWN_DAYS, eligibility
from ..services.notifications import get_notification_service
from ..validators import age_from, clean, normalise_phone, parse_date, valid_phone

bp = Blueprint("donors", __name__, url_prefix="/donors")


def _greeting() -> str:
    hour = datetime.now().hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


@bp.get("/dashboard")
@donor_required
def dashboard():
    donor = current_donor()
    user = current_user()
    elig = eligibility(donor["last_donation_date"])
    last = donor["last_donation_date"]
    if isinstance(last, str) and last:
        last = datetime.strptime(last[:10], "%Y-%m-%d").date()
    cooldown_progress = 100
    if last:
        cooldown_progress = max(0, min(100, round((date.today() - last).days / COOLDOWN_DAYS * 100)))

    incoming = query(
        """
        SELECT m.id AS match_id, m.score, m.distance_km, m.notified_at,
               r.id AS request_id, r.patient_name, r.blood_group, r.units,
               r.hospital_name, r.city, r.urgency, r.needed_by, r.status AS request_status
        FROM request_matches m
        JOIN blood_requests r ON r.id = m.request_id
        WHERE m.donor_id = %s AND m.status = 'notified'
          AND r.status IN ('pending','verified','matching')
        ORDER BY FIELD(r.urgency, 'critical','urgent','planned'), m.notified_at DESC
        LIMIT 12
        """,
        (donor["id"],),
    )

    accepted = query(
        """
        SELECT m.id AS match_id, m.status AS match_status, m.responded_at, m.distance_km,
               r.id AS request_id, r.patient_name, r.blood_group, r.units,
               r.hospital_name, r.city, r.urgency, r.contact_phone, r.status AS request_status,
               r.notes, u.name AS requester_name
        FROM request_matches m
        JOIN blood_requests r ON r.id = m.request_id
        JOIN users u ON u.id = r.requester_id
        WHERE m.donor_id = %s AND m.status IN ('accepted','donated')
        ORDER BY m.responded_at DESC
        LIMIT 10
        """,
        (donor["id"],),
    )

    history = query(
        """
        SELECT donated_on, hospital_name, city, units, notes
        FROM donation_history
        WHERE donor_id = %s
        ORDER BY donated_on DESC
        LIMIT 8
        """,
        (donor["id"],),
    )

    notifications = query(
        """
        SELECT id, subject, body, status, created_at, request_id, channel
        FROM notifications
        WHERE user_id = %s AND channel = 'inapp'
        ORDER BY created_at DESC
        LIMIT 6
        """,
        (user["id"],),
    )

    counts = query(
        """
        SELECT
          SUM(status = 'notified') AS waiting,
          SUM(status IN ('accepted','donated')) AS accepted_total,
          SUM(status = 'declined') AS declined_total,
          COUNT(*) AS asked_total
        FROM request_matches WHERE donor_id = %s
        """,
        (donor["id"],),
        one=True,
    ) or {}
    waiting = int(counts.get("waiting") or 0)
    accepted_total = int(counts.get("accepted_total") or 0)
    declined_total = int(counts.get("declined_total") or 0)
    asked_total = int(counts.get("asked_total") or 0)
    response_rate = (
        round((accepted_total + declined_total) / max(asked_total, 1) * 100)
        if asked_total
        else None
    )

    return render_template(
        "donors/dashboard.html",
        donor=donor,
        eligibility=elig,
        cooldown_progress=cooldown_progress,
        incoming=incoming,
        accepted=accepted,
        history=history,
        notifications=notifications,
        waiting=waiting,
        accepted_total=accepted_total,
        declined_total=declined_total,
        response_rate=response_rate,
        greeting=_greeting(),
    )


@bp.get("/profile")
@donor_required
def profile():
    donor = current_donor()
    elig = eligibility(donor["last_donation_date"])
    return render_template(
        "donors/profile.html",
        donor=donor,
        eligibility=elig,
        blood_groups=BLOOD_GROUPS,
        city_names=list(CITIES.keys()),
    )


@bp.post("/profile")
@donor_required
def update_profile():
    donor = current_donor()
    user = current_user()
    errors: dict[str, str] = {}
    values = {
        "name": clean(request.form.get("name")),
        "phone": clean(request.form.get("phone")),
        "blood_group": clean(request.form.get("blood_group")),
        "date_of_birth": clean(request.form.get("date_of_birth")),
        "weight_kg": clean(request.form.get("weight_kg")),
        "city": clean(request.form.get("city")),
        "area": clean(request.form.get("area"))[:120],
    }

    if len(values["name"]) < 2 or len(values["name"]) > 120:
        errors["name"] = "Enter the name you want hospitals to see."
    if not valid_phone(values["phone"]):
        errors["phone"] = "Use a 10-digit mobile number, or +91 followed by the number."
    if values["blood_group"] not in BLOOD_GROUPS:
        errors["blood_group"] = "Choose a blood group from the list."
    dob = parse_date(values["date_of_birth"])
    if not dob:
        errors["date_of_birth"] = "Enter your date of birth."
    else:
        age = age_from(dob)
        if age is None or age < 18 or age > 65:
            errors["date_of_birth"] = "Donors must be between 18 and 65 years old."
    try:
        weight = float(values["weight_kg"])
    except (TypeError, ValueError):
        weight = 0
    if weight < 50 or weight > 250:
        errors["weight_kg"] = "Whole-blood donation requires at least 50 kg."
    if values["city"] not in CITIES:
        errors["city"] = "Choose the city you can donate in."

    if errors:
        for message in errors.values():
            flash(message, "error")
        return (
            render_template(
                "donors/profile.html",
                donor={**donor, **values},
                eligibility=eligibility(donor["last_donation_date"]),
                blood_groups=BLOOD_GROUPS,
                city_names=list(CITIES.keys()),
                errors=errors,
            ),
            422,
        )

    phone = normalise_phone(values["phone"])
    lat, lng = donor_coordinates(values["city"], values["area"])
    with transaction() as cur:
        cur.execute(
            "UPDATE users SET name = %s, phone = %s WHERE id = %s",
            (values["name"], phone, user["id"]),
        )
        cur.execute(
            "UPDATE donors SET blood_group = %s, date_of_birth = %s, weight_kg = %s, "
            "city = %s, area = %s, latitude = %s, longitude = %s, phone = %s WHERE id = %s",
            (
                values["blood_group"],
                dob,
                weight,
                values["city"],
                values["area"],
                lat,
                lng,
                phone,
                donor["id"],
            ),
        )
    log_audit("donor.profile_updated", "donor", donor["id"], {"city": values["city"]})
    flash("Profile saved. Matching uses these details straight away.", "success")
    return redirect(url_for("donors.profile"))


@bp.post("/availability")
@donor_required
def toggle_availability():
    donor = current_donor()
    action = clean(request.form.get("availability"))
    available = 1 if action in ("on", "1", "available", "true") else 0
    execute("UPDATE donors SET availability = %s WHERE id = %s", (available, donor["id"]))
    log_audit(
        "donor.availability_changed",
        "donor",
        donor["id"],
        {"availability": bool(available)},
    )
    if available:
        flash("You’re marked available. We’ll only contact you when the blood group and city fit.", "success")
    else:
        flash("Paused. You won’t be matched to new requests until you switch this back on.", "info")
    return redirect(safe_next(request.form.get("next"), "donors.dashboard"))


@bp.post("/requests/<int:match_id>/respond")
@donor_required
def respond(match_id: int):
    donor = current_donor()
    action = clean(request.form.get("action"))
    if action not in ("accept", "decline"):
        flash("Choose accept or decline.", "error")
        return redirect(url_for("donors.dashboard"))

    match = query(
        """
        SELECT m.*, r.requester_id, r.patient_name, r.hospital_name, r.city,
               r.blood_group, r.urgency, r.status AS request_status, r.contact_phone,
               r.id AS req_id
        FROM request_matches m
        JOIN blood_requests r ON r.id = m.request_id
        WHERE m.id = %s AND m.donor_id = %s
        """,
        (match_id, donor["id"]),
        one=True,
    )
    if not match:
        flash("That request isn’t linked to your account.", "error")
        return redirect(url_for("donors.dashboard"))
    if match["status"] != "notified":
        flash("You’ve already responded to this request.", "info")
        return redirect(url_for("donors.dashboard"))
    if match["request_status"] not in ("pending", "verified", "matching"):
        flash("This request has already been closed.", "info")
        return redirect(url_for("donors.dashboard"))

    new_status = "accepted" if action == "accept" else "declined"
    updated = execute(
        "UPDATE request_matches SET status = %s, responded_at = NOW() "
        "WHERE id = %s AND status = 'notified'",
        (new_status, match_id),
    )
    if not updated:
        flash("Someone else’s click got there first. Refresh your dashboard.", "info")
        return redirect(url_for("donors.dashboard"))

    log_audit(
        f"donor.match_{new_status}",
        "request_match",
        match_id,
        {"request_id": match["req_id"]},
    )

    if action == "accept":
        req = query("SELECT * FROM blood_requests WHERE id = %s", (match["req_id"],), one=True)
        donor_full = {
            "name": current_user()["name"],
            "blood_group": donor["blood_group"],
            "phone": donor["phone"],
            "city": donor["city"],
            "area": donor["area"],
        }
        try:
            get_notification_service().notify_requester_accepted(req, donor_full)
        except Exception:
            from flask import current_app

            current_app.logger.exception("Could not notify requester about acceptance")
        flash(
            "You’re on the list. Your phone number is now visible to the family — "
            "call the hospital blood bank to agree a time before you travel.",
            "success",
        )
    else:
        flash(
            "Declined, no explanation needed. We’ll ask the next compatible donor.",
            "info",
        )
    return redirect(url_for("donors.dashboard") + "#responses")


@bp.post("/notifications/read")
@donor_required
def mark_notifications_read():
    execute(
        "UPDATE notifications SET status = 'read', read_at = NOW() "
        "WHERE user_id = %s AND channel = 'inapp' AND status = 'sent'",
        (current_user()["id"],),
    )
    flash("Notifications marked as read.", "info")
    return redirect(url_for("donors.dashboard") + "#notifications")
