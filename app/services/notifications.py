"""Outbound notifications, with a swappable provider.

In-app rows always go to MySQL. Email/SMS are simulated by the console
provider in development; swapping in a real provider means implementing two
methods and changing NOTIFY_PROVIDER.
"""
from __future__ import annotations

from flask import current_app, url_for

from ..db import execute


class BaseNotificationProvider:
    name = "base"

    def send_email(self, to: str, subject: str, body: str) -> bool:  # pragma: no cover
        raise NotImplementedError

    def send_sms(self, to: str, body: str) -> bool:  # pragma: no cover
        raise NotImplementedError


class ConsoleProvider(BaseNotificationProvider):
    name = "console"

    def _print(self, channel: str, to: str, subject: str, body: str) -> bool:
        current_app.logger.info(
            "\n┌─ simulated %s ───────────────────────────────────────────\n"
            "│ to:      %s\n"
            "│ subject: %s\n"
            "├──────────────────────────────────────────────────────────\n%s\n"
            "└──────────────────────────────────────────────────────────",
            channel.upper(),
            to,
            subject,
            "\n".join(f"│ {line}" for line in body.splitlines()),
        )
        print(
            f"\n--- [SIMULATED {channel.upper()}] to {to} ---\n"
            f"Subject: {subject}\n{body}\n--- end ---\n"
        )
        return True

    def send_email(self, to: str, subject: str, body: str) -> bool:
        return self._print("email", to, subject, body)

    def send_sms(self, to: str, body: str) -> bool:
        return self._print("sms", to, "Rakt Setu", body)


class NullProvider(BaseNotificationProvider):
    name = "null"

    def send_email(self, to: str, subject: str, body: str) -> bool:
        return False

    def send_sms(self, to: str, body: str) -> bool:
        return False


PROVIDERS = {"console": ConsoleProvider, "null": NullProvider}


class NotificationService:
    def __init__(self, provider: BaseNotificationProvider):
        self.provider = provider

    def _store(
        self,
        user_id: int,
        channel: str,
        subject: str,
        body: str,
        request_id: int | None,
        status: str = "sent",
    ) -> None:
        execute(
            "INSERT INTO notifications (user_id, request_id, channel, subject, body, status) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (user_id, request_id, channel, subject[:180], body, status),
        )

    def send(
        self,
        user_id: int,
        subject: str,
        body: str,
        *,
        request_id: int | None = None,
        email: str | None = None,
        phone: str | None = None,
        channels=("inapp",),
    ) -> None:
        if "inapp" in channels:
            self._store(user_id, "inapp", subject, body, request_id)
        if "email" in channels:
            ok = False
            if email:
                try:
                    ok = self.provider.send_email(email, subject, body)
                except Exception:
                    current_app.logger.exception("Email provider failed")
            self._store(user_id, "email", subject, body, request_id, "sent" if ok else "failed")
        if "sms" in channels:
            ok = False
            if phone:
                compact = f"Rakt Setu: {subject[:80]}. Open your dashboard to respond."
                try:
                    ok = self.provider.send_sms(phone, compact)
                except Exception:
                    current_app.logger.exception("SMS provider failed")
            self._store(user_id, "sms", subject, body, request_id, "sent" if ok else "failed")

    # -- composed messages -------------------------------------------------
    def notify_donor_match(self, donor: dict, request: dict) -> None:
        distance = donor.get("distance_km")
        place = f"{request['hospital_name']}, {request['city']}"
        where = f"{distance:.1f} km away" if distance is not None else "in your city"
        subject = f"{request['blood_group']} needed near {request['city']}"
        body = (
            f"Hello {donor.get('name', 'there')},\n\n"
            f"A verified request needs {request['units']} unit(s) of {request['blood_group']} "
            f"at {place} — about {where}. It is marked {request['urgency']}.\n\n"
            f"If you can donate, open your dashboard and accept:\n"
            f"{url_for('donors.dashboard', _external=True)}\n\n"
            f"Please only accept if you are able to travel. Declining is okay — it helps us "
            f"ask the next person sooner.\n\n— Rakt Setu / Team COSMOS"
        )
        self.send(
            donor["user_id"],
            subject,
            body,
            request_id=request["id"],
            email=donor.get("email"),
            phone=donor.get("phone") or donor.get("user_phone"),
            channels=("inapp", "email", "sms"),
        )

    def notify_requester_accepted(self, request: dict, donor: dict) -> None:
        requester_id = request["requester_id"]
        subject = f"{donor['name']} accepted your request for {request['patient_name']}"
        body = (
            f"Good news.\n\n"
            f"{donor['name']} ({donor['blood_group']}) has accepted your request for "
            f"{request['patient_name']} at {request['hospital_name']}.\n\n"
            f"Phone: {donor['phone']}\n"
            f"Area: {donor.get('area') or donor.get('city')}\n\n"
            f"Please call to confirm the time with the hospital blood bank. Treat this "
            f"number with care — it was shared for this donation only.\n\n"
            f"Track the request: {url_for('requests.detail', request_id=request['id'], _external=True)}"
        )
        self.send(
            requester_id,
            subject,
            body,
            request_id=request["id"],
            channels=("inapp", "email"),
        )


def get_notification_service() -> NotificationService:
    key = current_app.config.get("NOTIFY_PROVIDER", "console")
    cached = current_app.extensions.get("notification_service")
    if cached and getattr(cached, "_provider_key", None) == key:
        return cached
    provider_cls = PROVIDERS.get(key, ConsoleProvider)
    service = NotificationService(provider_cls())
    service._provider_key = key  # type: ignore[attr-defined]
    current_app.extensions["notification_service"] = service
    return service
