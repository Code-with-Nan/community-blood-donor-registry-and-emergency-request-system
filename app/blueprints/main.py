"""Public pages: home, how it works, find donors, about, contact."""
from __future__ import annotations

import time
from datetime import datetime

from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from ..db import query
from ..lookup import BLOOD_GROUPS, CITIES
from ..security import log_audit
from ..services.notifications import get_notification_service
from ..services.reports import registry_counts
from ..validators import clean, clean_multiline, valid_email

bp = Blueprint("main", __name__)

CONTACT_TOPICS = (
    "I need help with a request",
    "A question about donating",
    "Hospital or blood bank partnership",
    "Something else",
)


@bp.get("/")
def home():
    counts = registry_counts()
    fulfilled = query(
        "SELECT COUNT(*) AS n FROM blood_requests WHERE status = 'fulfilled'",
        one=True,
    )["n"]
    recent_requests = query(
        """
        SELECT r.id, r.patient_name, r.blood_group, r.units, r.hospital_name, r.city,
               r.urgency, r.created_at
        FROM blood_requests r
        WHERE r.status IN ('verified','matching')
        ORDER BY FIELD(r.urgency, 'critical','urgent','planned'), r.created_at DESC
        LIMIT 4
        """
    )
    compatibility = {
        "O-": ["O-"],
        "O+": ["O-", "O+"],
        "A-": ["O-", "A-"],
        "A+": ["O-", "O+", "A-", "A+"],
        "B-": ["O-", "B-"],
        "B+": ["O-", "O+", "B-", "B+"],
        "AB-": ["O-", "A-", "B-", "AB-"],
        "AB+": ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"],
    }
    return render_template(
        "main/home.html",
        counts=counts,
        fulfilled=fulfilled,
        recent_requests=recent_requests,
        compatibility=compatibility,
        now=datetime.now(),
    )


@bp.get("/how-it-works")
def how_it_works():
    compatibility = {
        "O-": ["O-"],
        "O+": ["O-", "O+"],
        "A-": ["O-", "A-"],
        "A+": ["O-", "O+", "A-", "A+"],
        "B-": ["O-", "B-"],
        "B+": ["O-", "O+", "B-", "B+"],
        "AB-": ["O-", "A-", "B-", "AB-"],
        "AB+": ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"],
    }
    return render_template("main/how_it_works.html", compatibility=compatibility)


@bp.get("/find-donors")
def find_donors():
    group = request.args.get("blood_group", "")
    city = request.args.get("city", "")
    if group not in BLOOD_GROUPS:
        group = ""
    if city not in CITIES:
        city = ""
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 24

    clauses = [
        "d.verified = 1",
        "d.availability = 1",
        "u.is_active = 1",
        "(d.last_donation_date IS NULL OR d.last_donation_date <= DATE_SUB(CURDATE(), INTERVAL 90 DAY))",
    ]
    params: list = []
    if group:
        clauses.append("d.blood_group = %s")
        params.append(group)
    if city:
        clauses.append("d.city = %s")
        params.append(city)
    where = "WHERE " + " AND ".join(clauses)

    total = query(
        f"SELECT COUNT(*) AS n FROM donors d JOIN users u ON u.id = d.user_id {where}",
        tuple(params),
        one=True,
    )["n"]
    pages = max(1, (int(total) + per_page - 1) // per_page)
    page = min(page, pages)
    rows = query(
        f"""
        SELECT d.blood_group, d.city, d.area, d.total_donations, d.last_donation_date,
               d.verified, u.name
        FROM donors d
        JOIN users u ON u.id = d.user_id
        {where}
        ORDER BY d.city ASC, d.blood_group ASC, d.total_donations DESC, u.name ASC
        LIMIT %s OFFSET %s
        """,
        tuple(params + [per_page, (page - 1) * per_page]),
    )
    all_counts = query(
        """
        SELECT d.blood_group, COUNT(*) AS n
        FROM donors d JOIN users u ON u.id = d.user_id
        WHERE d.verified = 1 AND d.availability = 1 AND u.is_active = 1
          AND (d.last_donation_date IS NULL
               OR d.last_donation_date <= DATE_SUB(CURDATE(), INTERVAL 90 DAY))
        GROUP BY d.blood_group
        """
    )
    supply = {row["blood_group"]: row["n"] for row in all_counts}
    return render_template(
        "main/find_donors.html",
        donors=rows,
        group=group,
        city=city,
        total=total,
        page=page,
        pages=pages,
        supply=supply,
    )


@bp.get("/about")
def about():
    counts = registry_counts()
    return render_template("main/about.html", counts=counts)


@bp.route("/contact", methods=["GET", "POST"])
def contact():
    form = {"topic": CONTACT_TOPICS[0]}
    errors: dict[str, str] = {}
    if request.method == "POST":
        last = session.get("contact_last_at", 0)
        if time.time() - last < 60:
            flash("One message at a time — please wait a minute before sending another.", "info")
            return redirect(url_for("main.contact"))

        form = {key: clean(value) for key, value in request.form.items()}
        form["message"] = clean_multiline(request.form.get("message"), 2000)
        if len(form.get("name", "")) < 2:
            errors["name"] = "Tell us what to call you."
        if not valid_email(form.get("email", "")):
            errors["email"] = "We need a working email to reply."
        if form.get("topic") not in CONTACT_TOPICS:
            errors["topic"] = "Choose the closest topic."
        if len(form.get("message", "")) < 20:
            errors["message"] = "A sentence or two helps us route this to the right person."
        if len(form.get("message", "")) > 2000:
            errors["message"] = "Keep the message under 2,000 characters."

        if not errors:
            details = {
                "name": form["name"],
                "email": form["email"],
                "topic": form["topic"],
                "message": form["message"],
            }
            log_audit("contact.message", details=details)
            try:
                admins = query("SELECT id, email FROM users WHERE role = 'admin' AND is_active = 1")
                for admin in admins:
                    get_notification_service().send(
                        admin["id"],
                        f"Contact form: {form['topic']}",
                        f"From {form['name']} <{form['email']}>\n\n{form['message']}",
                        email=admin["email"],
                        channels=("inapp", "email"),
                    )
            except Exception:
                from flask import current_app

                current_app.logger.exception("Could not deliver contact message notification")
            session["contact_last_at"] = time.time()
            flash("Message received. A person from the team will reply by email.", "success")
            return redirect(url_for("main.contact"))

    return render_template(
        "main/contact.html",
        form=form,
        errors=errors,
        topics=CONTACT_TOPICS,
    )


@bp.get("/healthz")
def healthz():
    try:
        query("SELECT 1", one=True)
    except Exception:
        return jsonify({"ok": False, "database": "unreachable"}), 503
    return jsonify({"ok": True, "service": "rakt-setu"})
