"""Registry desk: verification queue, people, donors and reports."""
from __future__ import annotations

import csv
import io
from datetime import date

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from ..db import execute, query
from ..lookup import BLOOD_GROUPS, CITIES, STATUSES, URGENCIES
from ..security import admin_required, current_user, log_audit
from ..services import reports
from ..services.matching import create_matches
from ..services.notifications import get_notification_service
from ..services.request_flow import close_request, fulfil_request, get_request
from ..validators import clean, parse_date

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@admin_required
def dashboard():
    stats = reports.dashboard_stats()
    queue = reports.open_queue(8)
    accepted = reports.recent_accepted(6)
    groups = reports.group_rows({})
    cities = reports.city_rows({})[:6]
    max_group = max([max(g["open_units"], g["donors"]) for g in groups] + [1])
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        queue=queue,
        accepted=accepted,
        groups=groups,
        cities=cities,
        max_group=max_group,
    )


@bp.get("/requests")
@admin_required
def requests_list():
    filters = reports.parse_filters(request.args)
    rows = reports.request_rows(filters, limit=150)
    summary = reports.summary(filters)
    return render_template(
        "admin/requests.html",
        requests=rows,
        filters=filters,
        summary=summary,
        statuses=STATUSES,
        urgencies=URGENCIES,
        blood_groups=BLOOD_GROUPS,
        city_names=list(CITIES.keys()),
    )


@bp.post("/requests/<int:request_id>/verify")
@admin_required
def verify_request(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    if req["status"] != "pending":
        flash("Only requests awaiting verification can be verified.", "error")
        return redirect(url_for("requests.detail", request_id=request_id))

    updated = execute(
        "UPDATE blood_requests SET status = 'verified', verified_at = NOW(), verified_by = %s "
        "WHERE id = %s AND status = 'pending'",
        (current_user()["id"], request_id),
    )
    if not updated:
        flash("That request changed just now. Refresh the queue.", "info")
        return redirect(url_for("admin.requests_list"))

    log_audit("request.verified", "blood_request", request_id)
    result = create_matches(request_id)
    count = result["count"]

    try:
        get_notification_service().send(
            req["requester_id"],
            f"Request #{request_id} checked and opened",
            (
                f"Your request for {req['patient_name']} has been checked by the registry desk.\n\n"
                + (
                    f"{count} compatible donor{'s' if count != 1 else ''} "
                    f"{'have' if count != 1 else 'has'} been notified. You’ll receive another "
                    f"message as soon as someone accepts.\n\n"
                    if count
                    else "There are no available, eligible donors for this group and city right "
                    "now. The desk will keep the request open and try again as donors become "
                    "available.\n\n"
                )
                + f"Track it here: {url_for('requests.detail', request_id=request_id, _external=True)}"
            ),
            request_id=request_id,
            channels=("inapp",),
        )
    except Exception:
        from flask import current_app

        current_app.logger.exception("Could not notify requester after verification")

    if count:
        flash(
            f"Verified. {count} donor{'s' if count != 1 else ''} notified with an in-app alert, "
            f"simulated email and SMS.",
            "success",
        )
    else:
        flash(
            "Verified, but no eligible donors were found for this group and city. "
            "The request stays open so you can retry later.",
            "info",
        )
    return redirect(url_for("requests.detail", request_id=request_id))


@bp.post("/requests/<int:request_id>/reject")
@admin_required
def reject_request(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    try:
        close_request(
            req,
            "rejected",
            current_user()["id"],
            clean(request.form.get("reason"))[:500],
        )
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash("Request not accepted. The requester has been told why, if you left a note.", "success")
    return redirect(url_for("admin.requests_list"))


@bp.post("/requests/<int:request_id>/close")
@admin_required
def close(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    try:
        close_request(
            req,
            "cancelled",
            current_user()["id"],
            clean(request.form.get("reason"))[:500],
        )
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash("Request closed. Accepted donors were told not to travel.", "success")
    return redirect(url_for("requests.detail", request_id=request_id))


@bp.post("/requests/<int:request_id>/fulfil")
@admin_required
def fulfil(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    try:
        count = fulfil_request(req, current_user()["id"])
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash(
            f"Marked fulfilled. {count} donation{'s' if count != 1 else ''} recorded and "
            f"the donor cooldown updated.",
            "success",
        )
    return redirect(url_for("requests.detail", request_id=request_id))


@bp.post("/requests/<int:request_id>/rematch")
@admin_required
def rematch(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    if req["status"] not in ("verified", "matching"):
        flash("Only open, verified requests can be re-matched.", "error")
        return redirect(url_for("requests.detail", request_id=request_id))
    result = create_matches(request_id)
    log_audit("request.rematched", "blood_request", request_id, {"new_matches": result["count"]})
    if result["count"]:
        flash(
            f"{result['count']} more donor{'s' if result['count'] != 1 else ''} notified. "
            f"Existing matches were left alone.",
            "success",
        )
    else:
        flash(
            "No additional eligible donors found. Donors inside the 90-day cooldown, "
            "paused donors and those already asked are skipped.",
            "info",
        )
    return redirect(url_for("requests.detail", request_id=request_id))


@bp.get("/users")
@admin_required
def users():
    role = request.args.get("role", "")
    state = request.args.get("state", "")
    q = clean(request.args.get("q"))[:100]
    clauses, params = [], []
    if role in ("donor", "requester", "admin"):
        clauses.append("u.role = %s")
        params.append(role)
    if state == "active":
        clauses.append("u.is_active = 1")
    elif state == "paused":
        clauses.append("u.is_active = 0")
    if q:
        clauses.append("(u.name LIKE %s OR u.email LIKE %s)")
        like = f"%{q}%"
        params.extend([like, like])
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    rows = query(
        f"""
        SELECT u.id, u.name, u.email, u.phone, u.role, u.is_active, u.created_at,
               u.last_login_at, d.blood_group, d.city, d.verified AS donor_verified
        FROM users u
        LEFT JOIN donors d ON d.user_id = u.id
        {where}
        ORDER BY FIELD(u.role, 'admin','donor','requester'), u.created_at DESC
        LIMIT 200
        """,
        tuple(params),
    )
    counts = query(
        "SELECT role, COUNT(*) AS n FROM users GROUP BY role"
    )
    count_map = {row["role"]: row["n"] for row in counts}
    return render_template(
        "admin/users.html",
        users=rows,
        role=role,
        state=state,
        q=q,
        count_map=count_map,
    )


@bp.post("/users/<int:user_id>/toggle")
@admin_required
def toggle_user(user_id: int):
    user = query("SELECT id, name, role, is_active FROM users WHERE id = %s", (user_id,), one=True)
    if not user:
        abort(404)
    if user["id"] == current_user()["id"]:
        flash("You can’t pause your own desk account while you’re using it.", "error")
        return redirect(url_for("admin.users"))
    if user["role"] == "admin":
        flash("Admin accounts can’t be paused from this screen.", "error")
        return redirect(url_for("admin.users"))
    new_state = 0 if user["is_active"] else 1
    execute("UPDATE users SET is_active = %s WHERE id = %s", (new_state, user_id))
    log_audit("user.paused" if new_state == 0 else "user.restored", "user", user_id)
    flash(
        f"{user['name']} {'restored' if new_state else 'paused'}. "
        + ("They can sign in again." if new_state else "They can no longer sign in or be matched."),
        "success",
    )
    return redirect(request.referrer or url_for("admin.users"))


@bp.get("/donors")
@admin_required
def donors():
    group = request.args.get("blood_group", "")
    city = request.args.get("city", "")
    state = request.args.get("state", "")
    q = clean(request.args.get("q"))[:100]
    clauses, params = [], []
    if group in BLOOD_GROUPS:
        clauses.append("d.blood_group = %s")
        params.append(group)
    if city in CITIES:
        clauses.append("d.city = %s")
        params.append(city)
    if state == "verified":
        clauses.append("d.verified = 1")
    elif state == "unverified":
        clauses.append("d.verified = 0")
    elif state == "available":
        clauses.append("d.availability = 1")
    if q:
        clauses.append("(u.name LIKE %s OR u.email LIKE %s OR d.area LIKE %s)")
        like = f"%{q}%"
        params.extend([like, like, like])
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    rows = query(
        f"""
        SELECT d.*, u.name, u.email, u.is_active,
               (d.last_donation_date IS NULL OR d.last_donation_date <= DATE_SUB(CURDATE(), INTERVAL 90 DAY))
                 AS eligible,
               (SELECT COUNT(*) FROM request_matches m WHERE m.donor_id = d.id) AS asks
        FROM donors d
        JOIN users u ON u.id = d.user_id
        {where}
        ORDER BY d.verified ASC, d.created_at DESC
        LIMIT 250
        """,
        tuple(params),
    )
    total = query("SELECT COUNT(*) AS n FROM donors", one=True)["n"]
    verified = query("SELECT COUNT(*) AS n FROM donors WHERE verified = 1", one=True)["n"]
    return render_template(
        "admin/donors.html",
        donors=rows,
        group=group,
        city=city,
        state=state,
        q=q,
        total=total,
        verified_total=verified,
    )


@bp.post("/donors/<int:donor_id>/verify")
@admin_required
def verify_donor(donor_id: int):
    donor = query(
        "SELECT d.id, d.verified, u.name FROM donors d JOIN users u ON u.id = d.user_id "
        "WHERE d.id = %s",
        (donor_id,),
        one=True,
    )
    if not donor:
        abort(404)
    new_state = 0 if donor["verified"] else 1
    execute("UPDATE donors SET verified = %s WHERE id = %s", (new_state, donor_id))
    log_audit("donor.verified" if new_state else "donor.unverified", "donor", donor_id)
    flash(
        f"{donor['name']} {'is now on the matching registry' if new_state else 'removed from matching'}.",
        "success",
    )
    return redirect(request.referrer or url_for("admin.donors"))


@bp.get("/reports")
@admin_required
def reports_view():
    filters = reports.parse_filters(request.args)
    data = {
        "summary": reports.summary(filters),
        "groups": reports.group_rows(filters),
        "cities": reports.city_rows(filters),
        "monthly": reports.monthly_rows(filters),
        "rows": reports.request_rows(filters, limit=100),
    }
    export_args = {k: v for k, v in request.args.items() if v}
    return render_template(
        "admin/reports.html",
        filters=filters,
        data=data,
        export_args=export_args,
        statuses=STATUSES,
        urgencies=URGENCIES,
        blood_groups=BLOOD_GROUPS,
        city_names=list(CITIES.keys()),
    )


@bp.get("/reports/export.csv")
@admin_required
def export_csv():
    filters = reports.parse_filters(request.args)
    rows = reports.csv_rows(filters)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Request ID",
            "Created",
            "Patient",
            "Blood group",
            "Units",
            "Hospital",
            "City",
            "Urgency",
            "Status",
            "Contact",
            "Requester",
            "Requester email",
            "Fulfilled at",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["created_at"].strftime("%Y-%m-%d %H:%M") if row["created_at"] else "",
                row["patient_name"],
                row["blood_group"],
                row["units"],
                row["hospital_name"],
                row["city"],
                row["urgency"],
                row["status"],
                row["contact_phone"],
                row["requester_name"],
                row["requester_email"],
                row["fulfilled_at"].strftime("%Y-%m-%d %H:%M") if row["fulfilled_at"] else "",
            ]
        )
    log_audit("reports.exported", details={"rows": len(rows), "filters": filters})
    filename = f"rakt-setu-requests-{date.today().isoformat()}.csv"
    return Response(
        "\ufeff" + buffer.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@bp.get("/audit")
@admin_required
def audit():
    rows = reports.audit_rows(200)
    return render_template("admin/audit.html", rows=rows)
