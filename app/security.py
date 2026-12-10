"""Session handling, CSRF, role gates, audit logging and security headers."""
from __future__ import annotations

import hmac
import json
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    abort,
    current_app,
    flash,
    g,
    redirect,
    request,
    session,
    url_for,
)

from .db import execute, query


def csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def rotate_csrf() -> str:
    token = secrets.token_urlsafe(32)
    session["_csrf"] = token
    return token


def _load_user():
    g.user = None
    g.donor = None
    user_id = session.get("user_id")
    if not user_id:
        return
    user = query(
        "SELECT id, name, email, phone, role, is_active, created_at "
        "FROM users WHERE id = %s",
        (user_id,),
        one=True,
    )
    if not user or not user["is_active"]:
        session.clear()
        return
    g.user = user
    if user["role"] == "donor":
        g.donor = query("SELECT * FROM donors WHERE user_id = %s", (user_id,), one=True)


def _protect_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token")
        expected = session.get("_csrf")
        if not sent or not expected or not hmac.compare_digest(str(sent), str(expected)):
            abort(400, description="This form expired or was tampered with. Please try again.")


def _security_headers(response):
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), camera=(), microphone=()"
    )
    if getattr(g, "user", None) and request.endpoint != "static":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def init_app(app):
    app.before_request(_load_user)
    app.before_request(_protect_csrf)
    app.after_request(_security_headers)


def current_user():
    return getattr(g, "user", None)


def current_donor():
    return getattr(g, "donor", None)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Please sign in to continue.", "info")
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                flash("Please sign in to continue.", "info")
                next_url = request.full_path if request.query_string else request.path
                return redirect(url_for("auth.login", next=next_url))
            if user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def donor_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Please sign in to continue.", "info")
            return redirect(url_for("auth.login", next=request.path))
        if user["role"] != "donor" or not current_donor():
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    """Desk-only pages. Requester and donor accounts get a 403, not a redirect."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user:
            flash("Please sign in to the registry desk.", "info")
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        if user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def safe_next(target: str | None, fallback_endpoint: str = "main.home") -> str:
    """Only allow same-site relative redirects."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for(fallback_endpoint)


def log_audit(
    action: str,
    entity_type: str | None = None,
    entity_id: int | None = None,
    details: dict | str | None = None,
    actor_id: int | None = None,
):
    if actor_id is None:
        user = current_user()
        actor_id = user["id"] if user else None
    if isinstance(details, dict):
        details = json.dumps(details, default=str, ensure_ascii=False)
    ip = request.remote_addr if request else None
    try:
        execute(
            "INSERT INTO audit_log (actor_id, action, entity_type, entity_id, details, ip_address) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (actor_id, action[:80], entity_type, entity_id, details, ip),
        )
    except Exception:  # audit must never break the user's action
        current_app.logger.exception("Could not write audit log entry")


# ---------------------------------------------------------------------------
# Login throttling
# ---------------------------------------------------------------------------
def login_is_limited(email: str, ip: str) -> bool:
    window = current_app.config["LOGIN_WINDOW_MINUTES"]
    limit = current_app.config["LOGIN_MAX_ATTEMPTS"]
    since = datetime.now() - timedelta(minutes=window)
    row = query(
        "SELECT COUNT(*) AS failures FROM login_attempts "
        "WHERE email = %s AND ip_address = %s AND success = 0 AND attempted_at >= %s",
        (email.lower().strip(), ip, since),
        one=True,
    )
    return bool(row and row["failures"] >= limit)


def record_login_attempt(email: str, ip: str, success: bool) -> None:
    execute(
        "INSERT INTO login_attempts (email, ip_address, success) VALUES (%s, %s, %s)",
        (email.lower().strip()[:190], ip, 1 if success else 0),
    )
    # Opportunistic cleanup so the table does not grow without bound.
    execute(
        "DELETE FROM login_attempts WHERE attempted_at < %s",
        (datetime.now() - timedelta(days=2),),
    )
    if success:
        execute(
            "DELETE FROM login_attempts WHERE email = %s AND success = 0",
            (email.lower().strip(),),
        )
