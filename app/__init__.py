"""Application factory for Rakt Setu."""
from __future__ import annotations

from datetime import date, datetime

from flask import Flask, g, render_template, request

from .config import get_config
from .db import init_app as init_db
from .lookup import BLOOD_GROUPS, CITIES, OPEN_STATUSES, STATUSES, URGENCIES
from .security import init_app as init_security
from .security import current_user


def create_app(config_name: str | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(get_config(config_name))

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is missing.")

    init_db(app)
    init_security(app)

    from .blueprints.admin import bp as admin_bp
    from .blueprints.auth import bp as auth_bp
    from .blueprints.donors import bp as donors_bp
    from .blueprints.main import bp as main_bp
    from .blueprints.requests import bp as requests_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(donors_bp)
    app.register_blueprint(requests_bp)
    app.register_blueprint(admin_bp)

    _register_template_helpers(app)
    _register_error_pages(app)
    return app


def _register_template_helpers(app: Flask) -> None:
    from .lookup import hospital_names_for
    from .security import csrf_token

    @app.context_processor
    def inject_globals():
        unread = 0
        user = current_user()
        if user and user["role"] == "donor":
            from .db import query

            row = query(
                "SELECT COUNT(*) AS n FROM notifications "
                "WHERE user_id = %s AND channel = 'inapp' AND status = 'sent'",
                (user["id"],),
                one=True,
            )
            unread = row["n"] if row else 0
        return {
            "current_user": user,
            "current_donor": getattr(g, "donor", None),
            "csrf_token": csrf_token,
            "blood_groups": BLOOD_GROUPS,
            "cities": CITIES,
            "city_names": list(CITIES.keys()),
            "hospitals": {c: hospital_names_for(c) for c in CITIES},
            "urgencies": URGENCIES,
            "statuses": STATUSES,
            "open_statuses": OPEN_STATUSES,
            "unread_notifications": unread,
            "now_hour": datetime.now().hour,
            "nav_pending": 0,
            "current_year": datetime.now().year,
            "today": date.today(),
        }

    def portable_strftime(value, fmt: str) -> str:
        """strftime without the platform-specific ``%-`` modifier.

        Windows does not support ``%-d``/``%-I``, so those tokens are
        swapped for markers, formatted, then filled in without padding.
        """
        markers = {
            "%-d": "__DAY__",
            "%-m": "__MONTH__",
            "%-I": "__HOUR12__",
            "%-H": "__HOUR24__",
        }
        for token, marker in markers.items():
            fmt = fmt.replace(token, marker)
        text = value.strftime(fmt)
        replacements = {
            "__DAY__": str(value.day),
            "__MONTH__": str(value.month),
        }
        if hasattr(value, "hour"):
            replacements["__HOUR12__"] = str(int(value.strftime("%I")))
            replacements["__HOUR24__"] = str(value.hour)
        for marker, replacement in replacements.items():
            text = text.replace(marker, replacement)
        return text

    @app.template_filter("dt")
    def format_datetime(value, fmt="%-d %b %Y, %-I:%M %p"):
        if not value:
            return "—"
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return value
        return portable_strftime(value, fmt)

    @app.template_filter("dateonly")
    def format_date(value, fmt="%-d %b %Y"):
        if not value:
            return "—"
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                try:
                    value = datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    return value
        return portable_strftime(value, fmt)

    @app.template_filter("date_input")
    def date_input(value):
        if not value:
            return ""
        if isinstance(value, str):
            return value[:10]
        try:
            return value.strftime("%Y-%m-%d")
        except AttributeError:
            return ""

    @app.template_filter("short_date")
    def short_date(value):
        if not value:
            return "—"
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return value
        return value.strftime("%d %b")

    @app.template_filter("time_ago")
    def time_ago(value):
        if not value:
            return "—"
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError:
                return value
        now = datetime.now()
        seconds = (now - value).total_seconds()
        if seconds < 0:
            days = abs(seconds) / 86400
            if days < 1:
                return "today"
            if days < 2:
                return "tomorrow"
            return f"in {int(days)} days"
        if seconds < 60:
            return "just now"
        if seconds < 3600:
            minutes = int(seconds // 60)
            return f"{minutes} min ago"
        if seconds < 86400:
            hours = int(seconds // 3600)
            return f"{hours} hr ago" if hours > 1 else "1 hr ago"
        days = int(seconds // 86400)
        if days == 1:
            return "yesterday"
        if days < 30:
            return f"{days} days ago"
        months = days // 30
        return f"{months} mo ago" if months > 1 else "1 mo ago"

    @app.template_filter("initial")
    def initial(name):
        parts = [p for p in (name or "?").split() if p]
        if not parts:
            return "?"
        if len(parts) == 1:
            return parts[0][0].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    @app.template_filter("first_name")
    def first_name(name):
        return (name or "").split()[0] if name else "there"

    @app.template_filter("phone_display")
    def phone_display(value):
        digits = "".join(c for c in (value or "") if c.isdigit())
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 10:
            return f"{digits[:5]} {digits[5:]}"
        return value or "—"

    @app.template_filter("masked_name")
    def masked_name(name):
        parts = [p for p in (name or "").split() if p]
        if not parts:
            return "A donor"
        if len(parts) == 1:
            return parts[0]
        return f"{parts[0]} {parts[-1][0]}."

    @app.template_filter("status_label")
    def status_label(status):
        return STATUSES.get(status, (status or "").replace("_", " ").title())

    @app.template_filter("urgency_label")
    def urgency_label(urgency):
        return URGENCIES.get(urgency, {}).get("label", (urgency or "").title())

    @app.template_filter("json_safe")
    def json_safe(value):
        from markupsafe import Markup
        import json as _json

        return Markup(_json.dumps(value, default=str).replace("</", "<\\/"))


def _register_error_pages(app: Flask) -> None:
    @app.errorhandler(400)
    def bad_request(error):
        return (
            render_template(
                "errors/error.html",
                code=400,
                title="That request didn’t make sense",
                message=getattr(error, "description", "Some details were missing or expired."),
                hint="Go back, refresh the page and try again. Nothing was changed.",
            ),
            400,
        )

    @app.errorhandler(403)
    def forbidden(_error):
        return (
            render_template(
                "errors/error.html",
                code=403,
                title="This part is not yours to see",
                message="You’re signed in, but this page belongs to another account.",
                hint="If you think that’s wrong, sign out and back in, or write to the team.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(_error):
        return (
            render_template(
                "errors/error.html",
                code=404,
                title="We can’t find that page",
                message=f"The address “{request.path}” doesn’t lead anywhere on this site.",
                hint="Try the registry, or head back home and start again.",
            ),
            404,
        )

    @app.errorhandler(413)
    def too_large(_error):
        return (
            render_template(
                "errors/error.html",
                code=413,
                title="That file is too big",
                message="This form only accepts small text submissions.",
                hint="Remove any attachments and try again.",
            ),
            413,
        )

    @app.errorhandler(500)
    def server_error(error):
        app.logger.exception("Unhandled error: %s", error)
        return (
            render_template(
                "errors/error.html",
                code=500,
                title="Something broke on our side",
                message="The page failed before it finished loading. It has been logged.",
                hint="Please try once more. If it keeps happening, write to hello@raktsetu.in.",
            ),
            500,
        )
