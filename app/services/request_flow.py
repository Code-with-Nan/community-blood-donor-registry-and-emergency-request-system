"""Request lifecycle helpers shared by the requester, donor and admin views."""
from __future__ import annotations

from datetime import date, datetime

from flask import abort, current_app, url_for

from ..db import execute, query, transaction
from ..security import log_audit
from ..validators import clean
from .notifications import get_notification_service

OPEN = ("pending", "verified", "matching")


def get_request(request_id: int) -> dict | None:
    return query(
        """
        SELECT r.*, u.name AS requester_name, u.email AS requester_email
        FROM blood_requests r
        JOIN users u ON u.id = r.requester_id
        WHERE r.id = %s
        """,
        (request_id,),
        one=True,
    )


def matches_for(request_id: int) -> list[dict]:
    return query(
        """
        SELECT m.*, d.blood_group AS donor_group, d.city AS donor_city,
               d.area AS donor_area, d.phone AS donor_phone, d.total_donations,
               u.name AS donor_name, u.email AS donor_email
        FROM request_matches m
        JOIN donors d ON d.id = m.donor_id
        JOIN users u ON u.id = d.user_id
        WHERE m.request_id = %s
        ORDER BY FIELD(m.status, 'accepted','donated','notified','declined'),
                 m.score DESC
        """,
        (request_id,),
    )


def viewer_can_access(request: dict, user: dict, donor_id: int | None = None) -> bool:
    if not user:
        return False
    if user["role"] == "admin":
        return True
    if request["requester_id"] == user["id"]:
        return True
    if donor_id:
        return bool(
            query(
                "SELECT id FROM request_matches WHERE request_id = %s AND donor_id = %s",
                (request["id"], donor_id),
                one=True,
            )
        )
    return False


def build_timeline(request: dict, matches: list[dict]) -> list[dict]:
    notified = [m["notified_at"] for m in matches if m.get("notified_at")]
    accepted = [
        m["responded_at"]
        for m in matches
        if m.get("responded_at") and m.get("status") in ("accepted", "donated")
    ]
    delivered = any(m.get("status") == "donated" for m in matches)

    steps = [
        {
            "key": "submitted",
            "label": "Request submitted",
            "detail": "Waiting for the registry desk to check the details.",
            "at": request.get("created_at"),
        },
        {
            "key": "verified",
            "label": "Checked by the registry",
            "detail": "A human confirms the hospital and contact before donors are asked.",
            "at": request.get("verified_at"),
        },
        {
            "key": "notified",
            "label": "Compatible donors notified",
            "detail": "Nearby, eligible donors receive an in-app alert, email and SMS.",
            "at": min(notified) if notified else None,
        },
        {
            "key": "accepted",
            "label": "A donor accepted",
            "detail": "Contact details are shared with the requester at this point.",
            "at": min(accepted) if accepted else None,
        },
        {
            "key": "fulfilled",
            "label": "Donation recorded",
            "detail": "The hospital confirms the unit was received.",
            "at": request.get("fulfilled_at"),
        },
    ]

    status = request["status"]
    if status in ("cancelled", "rejected"):
        steps = [s for s in steps if s["key"] in ("submitted", "verified")]
        steps.append(
            {
                "key": "closed",
                "label": "Request not accepted" if status == "rejected" else "Request closed",
                "detail": "No further donors will be contacted about this request.",
                "at": request.get("updated_at"),
            }
        )
    elif status == "fulfilled":
        if delivered:
            steps[4]["detail"] = "A donation was recorded and the donor is in cooldown for 90 days."
    elif status == "matching":
        steps[4]["detail"] = "The hospital or family confirms once the transfusion happens."

    done = {s["key"] for s in steps if s["at"]}
    current_assigned = False
    for step in steps:
        if step["key"] in done:
            step["state"] = "done"
        elif status in OPEN and not current_assigned:
            step["state"] = "current"
            current_assigned = True
        else:
            step["state"] = "pending"
    return steps


def accepted_matches(request_id: int) -> list[dict]:
    return query(
        """
        SELECT m.id, m.donor_id, m.responded_at, m.distance_km, m.status,
               d.blood_group, d.phone, d.city, d.area, u.name
        FROM request_matches m
        JOIN donors d ON d.id = m.donor_id
        JOIN users u ON u.id = d.user_id
        WHERE m.request_id = %s AND m.status IN ('accepted','donated')
        ORDER BY m.responded_at ASC
        """,
        (request_id,),
    )


def fulfil_request(request: dict, actor_id: int) -> int:
    """Mark fulfilled, record donations and start the 90-day cooldown."""
    if request["status"] not in ("verified", "matching"):
        raise ValueError("Only a verified or matching request can be fulfilled.")

    donors = accepted_matches(request["id"])
    with transaction() as cur:
        cur.execute(
            "UPDATE blood_requests SET status = 'fulfilled', fulfilled_at = NOW() "
            "WHERE id = %s AND status IN ('verified','matching')",
            (request["id"],),
        )
        if cur.rowcount == 0:
            raise ValueError("This request changed just now. Refresh and try again.")
        for donor in donors:
            cur.execute(
                "UPDATE request_matches SET status = 'donated' WHERE id = %s",
                (donor["id"],),
            )
            cur.execute(
                "INSERT INTO donation_history "
                "(donor_id, request_id, donated_on, hospital_name, city, units, notes) "
                "VALUES (%s, %s, CURDATE(), %s, %s, 1, %s)",
                (
                    donor["donor_id"],
                    request["id"],
                    request["hospital_name"],
                    request["city"],
                    f"Recorded from request #{request['id']}",
                ),
            )
            cur.execute(
                "UPDATE donors SET last_donation_date = CURDATE(), "
                "total_donations = total_donations + 1 WHERE id = %s",
                (donor["donor_id"],),
            )

    log_audit(
        "request.fulfilled",
        "blood_request",
        request["id"],
        {"donors_recorded": len(donors)},
        actor_id=actor_id,
    )

    service = get_notification_service()
    try:
        service.send(
            request["requester_id"],
            f"Request for {request['patient_name']} marked fulfilled",
            f"Thank you for using Rakt Setu. Request #{request['id']} is now closed as "
            f"fulfilled.\n\nIf the transfusion has not happened, contact the registry desk "
            f"so we can reopen it.\n\n— Rakt Setu / Team COSMOS",
            request_id=request["id"],
            channels=("inapp",),
        )
        for donor in donors:
            donor_user = query(
                "SELECT u.id, u.email FROM donors d JOIN users u ON u.id = d.user_id "
                "WHERE d.id = %s",
                (donor["donor_id"],),
                one=True,
            )
            if donor_user:
                service.send(
                    donor_user["id"],
                    "Your donation has been recorded",
                    f"Thank you. The unit you gave for {request['patient_name']} at "
                    f"{request['hospital_name']} is now on your record. You are in the "
                    f"90-day cooldown, so you will not be asked again until it passes.",
                    request_id=request["id"],
                    email=donor_user.get("email"),
                    channels=("inapp", "email"),
                )
    except Exception:  # notifications must not undo the fulfilment
        current_app.logger.exception("Could not send fulfilment notifications")
    return len(donors)


def close_request(request: dict, status: str, actor_id: int, reason: str = "") -> None:
    if status not in ("cancelled", "rejected"):
        raise ValueError("Unsupported close status.")
    if request["status"] not in OPEN:
        raise ValueError("This request is already closed.")
    if status == "rejected" and request["status"] != "pending":
        raise ValueError("Only pending requests can be rejected.")

    with transaction() as cur:
        cur.execute(
            "UPDATE blood_requests SET status = %s WHERE id = %s AND status IN "
            "('pending','verified','matching')",
            (status, request["id"]),
        )
        if cur.rowcount == 0:
            raise ValueError("This request changed just now. Refresh and try again.")

    log_audit(
        f"request.{status}",
        "blood_request",
        request["id"],
        {"reason": clean(reason)[:500]},
        actor_id=actor_id,
    )

    service = get_notification_service()
    label = "closed" if status == "cancelled" else "not accepted"
    try:
        service.send(
            request["requester_id"],
            f"Request for {request['patient_name']} was {label}",
            (
                f"Request #{request['id']} for {request['patient_name']} at "
                f"{request['hospital_name']} has been {label}.\n"
                + (f"\nNote from the registry desk: {clean(reason)}\n" if clean(reason) else "")
                + "\nIf this was a mistake, write to the registry desk and we will look at it again.\n\n"
                "— Rakt Setu / Team COSMOS"
            ),
            request_id=request["id"],
            channels=("inapp",),
        )
        for match in accepted_matches(request["id"]):
            donor_user = query(
                "SELECT u.id, u.email, u.phone FROM donors d JOIN users u ON u.id = d.user_id "
                "WHERE d.id = %s",
                (match["donor_id"],),
                one=True,
            )
            if donor_user:
                service.send(
                    donor_user["id"],
                    f"Request #{request['id']} has been closed",
                    f"You had accepted a request for {request['patient_name']} at "
                    f"{request['hospital_name']}. The family or registry desk has closed it, "
                    f"so there is no need to travel. Thank you for offering.\n\n"
                    f"— Rakt Setu / Team COSMOS",
                    request_id=request["id"],
                    email=donor_user.get("email"),
                    phone=donor_user.get("phone"),
                    channels=("inapp", "email", "sms"),
                )
    except Exception:
        current_app.logger.exception("Could not send closure notifications")


def requester_contact_after_accept(request: dict, donor_id: int) -> dict | None:
    row = query(
        "SELECT status FROM request_matches WHERE request_id = %s AND donor_id = %s",
        (request["id"], donor_id),
        one=True,
    )
    if row and row["status"] in ("accepted", "donated"):
        return {
            "name": request["requester_name"],
            "phone": request["contact_phone"],
        }
    return None
