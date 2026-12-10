"""Registration, login and logout."""
from __future__ import annotations

import time
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from pymysql import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import execute, query, transaction
from ..lookup import CITIES, donor_coordinates
from ..security import (
    current_user,
    log_audit,
    login_is_limited,
    record_login_attempt,
    rotate_csrf,
    safe_next,
)
from ..validators import (
    age_from,
    clean,
    normalise_phone,
    parse_date,
    valid_email,
    valid_password,
    valid_phone,
)

bp = Blueprint("auth", __name__, url_prefix="/auth")

ROLE_COPY = {
    "donor": "I want to be on the donor registry",
    "requester": "I need blood for a patient",
}


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("donors.dashboard") if current_user()["role"] == "donor" else url_for("main.home"))

    form = {"role": "donor", "availability": "1"}
    errors: dict[str, str] = {}

    if request.method == "POST":
        form = {key: clean(value) for key, value in request.form.items()}
        form["role"] = form.get("role", "requester")
        form.setdefault("availability", "")

        name = form.get("name", "")
        email = form.get("email", "").lower()
        phone_raw = form.get("phone", "")
        phone = normalise_phone(phone_raw)
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        role = form.get("role", "")

        if len(name) < 2 or len(name) > 120:
            errors["name"] = "Write your full name, as it would appear on a donor card."
        if not valid_email(email):
            errors["email"] = "That email address doesn’t look complete."
        if not valid_phone(phone_raw):
            errors["phone"] = "Use a 10-digit Indian mobile number (or +91 and the number)."
        ok, message = valid_password(password)
        if not ok:
            errors["password"] = message
        if password != confirm:
            errors["confirm_password"] = "The two passwords don’t match."
        if role not in ("donor", "requester"):
            errors["role"] = "Choose one of the two account types."
        if not form.get("consent"):
            errors["consent"] = "Please confirm you understand how the registry is used."

        donor_data = None
        if role == "donor":
            blood_group = form.get("blood_group", "")
            dob = parse_date(form.get("date_of_birth"))
            weight = form.get("weight_kg", "")
            city = form.get("city", "")
            area = form.get("area", "")[:120]

            if blood_group not in ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"):
                errors["blood_group"] = "Pick your blood group. It’s on any recent test report."
            if not dob:
                errors["date_of_birth"] = "Enter your date of birth as YYYY-MM-DD."
            else:
                age = age_from(dob)
                if age is None or age < 18 or age > 65:
                    errors["date_of_birth"] = "Donors must be between 18 and 65 years old."
            try:
                weight_value = float(weight)
            except (TypeError, ValueError):
                weight_value = 0
            if weight_value < 50 or weight_value > 250:
                errors["weight_kg"] = "Whole-blood donation requires a weight of at least 50 kg."
            if city not in CITIES:
                errors["city"] = "Choose the city you can donate in."
            if not errors.get("blood_group") and not errors.get("date_of_birth"):
                donor_data = {
                    "blood_group": blood_group,
                    "date_of_birth": dob,
                    "weight_kg": weight_value,
                    "city": city,
                    "area": area,
                }

        if not errors:
            try:
                with transaction() as cur:
                    cur.execute(
                        "INSERT INTO users (name, email, password_hash, phone, role) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (
                            name,
                            email,
                            generate_password_hash(password, method="pbkdf2:sha256:600000"),
                            phone,
                            role,
                        ),
                    )
                    user_id = cur.lastrowid
                    if role == "donor":
                        lat, lng = donor_coordinates(donor_data["city"], donor_data["area"])
                        cur.execute(
                            "INSERT INTO donors "
                            "(user_id, blood_group, date_of_birth, weight_kg, city, area, "
                            " latitude, longitude, phone, availability, verified) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0)",
                            (
                                user_id,
                                donor_data["blood_group"],
                                donor_data["date_of_birth"],
                                donor_data["weight_kg"],
                                donor_data["city"],
                                donor_data["area"],
                                lat,
                                lng,
                                phone,
                                1 if form.get("availability") else 0,
                            ),
                        )
            except IntegrityError:
                errors["email"] = "An account with this email already exists. Try signing in."
            else:
                session.clear()
                session["user_id"] = user_id
                session.permanent = True
                rotate_csrf()
                log_audit(
                    "account.registered",
                    "user",
                    user_id,
                    {"role": role},
                    actor_id=user_id,
                )
                if role == "donor":
                    flash(
                        "You’re on the registry. A coordinator will check your donor details "
                        "before you appear in matches.",
                        "success",
                    )
                    return redirect(url_for("donors.dashboard"))
                flash("Account created. Tell us who needs blood, and where.", "success")
                return redirect(url_for("requests.new"))

    return render_template("auth/register.html", form=form, errors=errors, role_copy=ROLE_COPY)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("main.home"))

    next_url = request.args.get("next") or request.form.get("next") or ""
    email = ""
    error = None

    if request.method == "POST":
        email = clean(request.form.get("email")).lower()
        password = request.form.get("password", "")
        ip = request.remote_addr or "unknown"

        if login_is_limited(email, ip):
            error = (
                "Too many sign-in attempts from this device. Wait 15 minutes, "
                "or use the password reset link below."
            )
            return render_template("auth/login.html", email=email, next_url=next_url, error=error), 429

        user = query("SELECT * FROM users WHERE email = %s", (email,), one=True)
        if not user or not check_password_hash(user["password_hash"], password):
            record_login_attempt(email, ip, False)
            time.sleep(0.35)
            error = "Email or password is incorrect. Both are case-sensitive for the password."
        elif not user["is_active"]:
            record_login_attempt(email, ip, False)
            error = "This account has been paused. Write to the registry desk and we’ll take a look."
        else:
            record_login_attempt(email, ip, True)
            session.clear()
            session["user_id"] = user["id"]
            session.permanent = True
            rotate_csrf()
            execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (user["id"],))
            log_audit("auth.login", "user", user["id"], actor_id=user["id"])
            flash(f"Signed in as {user['name'].split()[0]}.", "success")
            if next_url:
                return redirect(safe_next(next_url))
            if user["role"] == "admin":
                return redirect(url_for("admin.dashboard"))
            if user["role"] == "donor":
                return redirect(url_for("donors.dashboard"))
            return redirect(url_for("requests.mine"))

    return render_template("auth/login.html", email=email, next_url=next_url, error=error)


@bp.post("/logout")
def logout():
    user = current_user()
    if user:
        log_audit("auth.logout", "user", user["id"], actor_id=user["id"])
    session.clear()
    flash("Signed out. The registry stays open.", "info")
    return redirect(url_for("main.home"))
