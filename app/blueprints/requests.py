"""Emergency request creation, tracking and live status."""
from __future__ import annotations

from datetime import datetime, timedelta

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from ..db import execute, query
from ..lookup import BLOOD_GROUPS, CITIES, OPEN_STATUSES, URGENCIES, resolve_location
from ..security import current_donor, current_user, login_required, log_audit
from ..services.notifications import get_notification_service
from ..services.request_flow import (
    accepted_matches,
    build_timeline,
    close_request,
    fulfil_request,
    get_request,
    matches_for,
    requester_contact_after_accept,
    viewer_can_access,
)
from ..validators import (
    clean,
    clean_multiline,
    normalise_phone,
    parse_datetime_local,
    parse_int,
    valid_phone,
)

bp = Blueprint("requests", __name__, url_prefix="/requests")


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    user = current_user()
    if user["role"] == "admin":
        return redirect(url_for("admin.requests_list"))

    form = {"city": request.args.get("city", ""), "urgency": "urgent", "units": "1"}
    errors: dict[str, str] = {}

    if request.method == "POST":
        form = {key: clean(value) for key, value in request.form.items()}
        form["notes"] = clean_multiline(request.form.get("notes"), 1000)

        patient_name = form.get("patient_name", "")
        patient_age = parse_int(form.get("patient_age"))
        blood_group = form.get("blood_group", "")
        units = parse_int(form.get("units"), 0)
        hospital = form.get("hospital_name", "")
        city = form.get("city", "")
        urgency = form.get("urgency", "")
        contact_raw = form.get("contact_phone", "")
        needed_by = parse_datetime_local(form.get("needed_by"))

        if len(patient_name) < 2 or len(patient_name) > 120:
            errors["patient_name"] = "Enter the patient’s name as it appears at the hospital."
        if form.get("patient_age") and (patient_age is None or patient_age < 0 or patient_age > 120):
            errors["patient_age"] = "Enter an age between 0 and 120, or leave it blank."
        if blood_group not in BLOOD_GROUPS:
            errors["blood_group"] = "Choose the blood group on the hospital request."
        if units is None or units < 1 or units > 10:
            errors["units"] = "Enter between 1 and 10 units."
        if len(hospital) < 3 or len(hospital) > 160:
            errors["hospital_name"] = "Name the hospital or blood bank where the donor should go."
        if city not in CITIES:
            errors["city"] = "Choose the city where the hospital is."
        if urgency not in URGENCIES:
            errors["urgency"] = "Choose how soon the blood is needed."
        if not valid_phone(contact_raw):
            errors["contact_phone"] = "Use a number the hospital or family will answer, with 10 digits."
        if needed_by and needed_by < datetime.now() - timedelta(hours=1):
            errors["needed_by"] = "That date has passed. Choose a future time, or leave it blank."
        if len(form.get("notes", "")) > 1000:
            errors["notes"] = "Keep the note under 1,000 characters."

        if not errors:
            location = resolve_location(city, hospital)
            request_id = execute(
                """
                INSERT INTO blood_requests
                  (requester_id, patient_name, patient_age, blood_group, units, hospital_name,
                   city, latitude, longitude, location_source, urgency, contact_phone, notes,
                   needed_by, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                """,
                (
                    user["id"],
                    patient_name,
                    patient_age,
                    blood_group,
                    units,
                    hospital,
                    city,
                    location.latitude,
                    location.longitude,
                    location.source,
                    urgency,
                    normalise_phone(contact_raw),
                    form.get("notes", ""),
                    needed_by,
                ),
            )
            log_audit(
                "request.created",
                "blood_request",
                request_id,
                {"blood_group": blood_group, "city": city, "urgency": urgency},
            )
            try:
                for admin in query(
                    "SELECT id, email FROM users WHERE role = 'admin' AND is_active = 1"
                ):
                    get_notification_service().send(
                        admin["id"],
                        f"New {urgency} request: {blood_group} at {hospital}, {city}",
                        f"{patient_name} needs {units} unit(s) of {blood_group}.\n"
                        f"Hospital: {hospital}, {city}\n"
                        f"Contact: {normalise_phone(contact_raw)}\n"
                        f"Request #{request_id} is waiting in the verification queue.\n\n"
                        f"Open the desk: {url_for('admin.requests_list', _external=True)}",
                        request_id=request_id,
                        email=admin["email"],
                        channels=("inapp", "email"),
                    )
            except Exception:
                from flask import current_app

                current_app.logger.exception("Could not notify admins about new request")

            if location.source == "city":
                flash(
                    "Request submitted. We couldn’t find that hospital in our list, so we’ll "
                    "use the city centre for distance estimates until it’s checked.",
                    "info",
                )
            else:
                flash("Request submitted. A coordinator checks it before donors are contacted.", "success")
            return redirect(url_for("requests.detail", request_id=request_id))

    return render_template(
        "requests/new.html",
        form=form,
        errors=errors,
        hospital_map={city: [h["name"] for h in hs] for city, hs in _hospitals().items()},
    )


def _hospitals():
    from ..lookup import HOSPITALS

    return HOSPITALS


@bp.get("/mine")
@login_required
def mine():
    user = current_user()
    if user["role"] == "admin":
        return redirect(url_for("admin.requests_list"))
    rows = query(
        """
        SELECT r.*,
               (SELECT COUNT(*) FROM request_matches m
                 WHERE m.request_id = r.id AND m.status = 'notified') AS notified_count,
               (SELECT COUNT(*) FROM request_matches m
                 WHERE m.request_id = r.id AND m.status IN ('accepted','donated')) AS accepted_count
        FROM blood_requests r
        WHERE r.requester_id = %s
        ORDER BY FIELD(r.status, 'matching','verified','pending','fulfilled','cancelled','rejected'),
                 r.created_at DESC
        """,
        (user["id"],),
    )
    open_count = sum(1 for row in rows if row["status"] in OPEN_STATUSES)
    accepted_total = sum(int(row["accepted_count"] or 0) for row in rows)
    return render_template(
        "requests/mine.html",
        requests=rows,
        open_count=open_count,
        accepted_total=accepted_total,
    )


@bp.get("/<int:request_id>")
@login_required
def detail(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    user = current_user()
    donor = current_donor()
    donor_id = donor["id"] if donor else None
    if not viewer_can_access(req, user, donor_id):
        abort(403)

    is_owner = user["id"] == req["requester_id"]
    is_admin = user["role"] == "admin"
    all_matches = matches_for(request_id)
    accepted = accepted_matches(request_id)
    own_match = None
    if donor:
        own_match = next((m for m in all_matches if m["donor_id"] == donor["id"]), None)

    if not (is_owner or is_admin):
        visible_matches = [own_match] if own_match else []
        accepted = [m for m in accepted if donor and m["donor_id"] == donor["id"]]
    else:
        visible_matches = all_matches

    timeline = build_timeline(req, all_matches)
    requester_contact = None
    if donor and own_match and own_match["status"] in ("accepted", "donated"):
        requester_contact = requester_contact_after_accept(req, donor["id"])

    return render_template(
        "requests/detail.html",
        req=req,
        timeline=timeline,
        matches=visible_matches,
        accepted=accepted,
        own_match=own_match,
        is_owner=is_owner,
        is_admin=is_admin,
        requester_contact=requester_contact,
        notified_count=sum(1 for m in all_matches if m["status"] == "notified"),
        declined_count=sum(1 for m in all_matches if m["status"] == "declined"),
        accepted_count=len(accepted),
        ux_urgency=URGENCIES.get(req["urgency"], {}),
    )


@bp.get("/<int:request_id>/status.json")
@login_required
def status_json(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    user = current_user()
    donor = current_donor()
    donor_id = donor["id"] if donor else None
    if not viewer_can_access(req, user, donor_id):
        abort(403)

    is_owner = user["id"] == req["requester_id"]
    is_admin = user["role"] == "admin"
    all_matches = matches_for(request_id)
    accepted = accepted_matches(request_id)
    timeline = build_timeline(req, all_matches)

    own_match = None
    if donor:
        own_match = next((m for m in all_matches if m["donor_id"] == donor["id"]), None)
    requester_contact = None
    if donor and own_match and own_match["status"] in ("accepted", "donated"):
        requester_contact = requester_contact_after_accept(req, donor["id"])

    notified_count = sum(1 for m in all_matches if m["status"] == "notified")
    declined_count = sum(1 for m in all_matches if m["status"] == "declined")
    updated_iso = req["updated_at"].isoformat() if req["updated_at"] else ""
    payload = {
        "status": req["status"],
        "status_label": {
            "pending": "Awaiting verification",
            "verified": "Verified",
            "matching": "Donors notified",
            "fulfilled": "Fulfilled",
            "cancelled": "Cancelled",
            "rejected": "Not accepted",
        }.get(req["status"], req["status"]),
        "urgency": req["urgency"],
        "accepted_count": len(accepted),
        "notified_count": notified_count,
        "declined_count": declined_count,
        "updated": updated_iso or None,
        "version": (
            f"{updated_iso}|{len(accepted)}|{notified_count}|{declined_count}|"
            f"{own_match['status'] if own_match else ''}"
        ),
        "timeline": [
            {
                "key": step["key"],
                "label": step["label"],
                "detail": step["detail"],
                "at": step["at"].isoformat() if step.get("at") else None,
                "state": step["state"],
            }
            for step in timeline
        ],
        "accepted": (
            [
                {
                    "name": m["name"],
                    "blood_group": m["blood_group"],
                    "phone": m["phone"],
                    "area": m["area"] or m["city"],
                    "responded_at": m["responded_at"].isoformat() if m["responded_at"] else None,
                    "status": m["status"],
                }
                for m in accepted
            ]
            if (is_owner or is_admin)
            else []
        ),
        "own_match": (
            {
                "status": own_match["status"],
                "distance_km": float(own_match["distance_km"]) if own_match["distance_km"] is not None else None,
            }
            if own_match
            else None
        ),
        "requester_contact": requester_contact,
    }
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.post("/<int:request_id>/cancel")
@login_required
def cancel(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    user = current_user()
    if user["id"] != req["requester_id"] and user["role"] != "admin":
        abort(403)
    if req["status"] not in ("pending", "verified", "matching"):
        flash("This request is already closed.", "info")
        return redirect(url_for("requests.detail", request_id=request_id))
    try:
        close_request(req, "cancelled", user["id"], clean(request.form.get("reason")))
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        flash("Request closed. Donors who accepted have been told not to travel.", "success")
    return redirect(url_for("requests.detail", request_id=request_id))


@bp.post("/<int:request_id>/fulfil")
@login_required
def fulfil(request_id: int):
    req = get_request(request_id)
    if not req:
        abort(404)
    user = current_user()
    if user["id"] != req["requester_id"] and user["role"] != "admin":
        abort(403)
    if req["status"] == "fulfilled":
        flash("This request is already marked fulfilled.", "info")
        return redirect(url_for("requests.detail", request_id=request_id))
    if req["status"] not in ("verified", "matching"):
        flash("Only a verified or matching request can be marked fulfilled.", "error")
        return redirect(url_for("requests.detail", request_id=request_id))
    try:
        count = fulfil_request(req, user["id"])
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        if count:
            flash(
                f"Marked fulfilled. {count} donor{'s' if count != 1 else ''} "
                f"added to the donation record and placed in the 90-day cooldown.",
                "success",
            )
        else:
            flash("Marked fulfilled. No donor was recorded against this request.", "info")
    return redirect(url_for("requests.detail", request_id=request_id))
