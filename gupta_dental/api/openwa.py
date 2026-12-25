from datetime import UTC, datetime
import re

import frappe

from gupta_dental.services.openwa_client import (
    GatewayError,
    OpenWA,
    clear_templates,
    path_id,
    template_payload,
)
from gupta_dental.services.otp import limit_requests
from gupta_dental.services.phone import phone_digits


@frappe.whitelist(methods=["POST"])
def dashboard():
    frappe.only_for("System Manager")
    client = gateway()
    session = request(client, "GET")
    stats = request(
        client, "GET", f"/stats/sessions/{client.session}", session_path=False
    )
    hours = {row["hour"]: row for row in stats.get("hourlyActivity", [])}
    messages = stats.get("messages", {})
    return {
        "session": {
            "id": session.get("id"),
            "name": session.get("name"),
            "status": session.get("status"),
            "phone": session.get("phone"),
            "last_active": utc_text(session.get("lastActive")),
            "last_error": (
                "OpenWA reported a session error." if session.get("lastError") else None
            ),
        },
        "messages": {
            field: messages.get(field, 0)
            for field in ("sent", "received", "today", "failed")
        },
        "hourly": [
            {
                "hour": hour,
                "sent": hours.get(hour, {}).get("sent", 0),
                "received": hours.get(hour, {}).get("received", 0),
            }
            for hour in range(24)
        ],
        "top_chats": [
            {
                "chat": row.get("chatId"),
                "chat_name": row.get("chatName"),
                "count": row.get("count", 0),
                "last_active": utc_text(row.get("lastActive")),
            }
            for row in stats.get("topChats", [])
        ],
    }


@frappe.whitelist(methods=["POST"])
def session_action(action: str):
    frappe.only_for("System Manager")
    if action not in {"start", "stop"}:
        frappe.throw("Choose start or stop.")
    client = gateway()
    result = request(client, "POST", f"/{action}")
    return {
        "session": {
            "status": result.get("status") or request(client, "GET").get("status")
        }
    }


@frappe.whitelist(methods=["POST"])
def pairing_code(mobile_no: str):
    frappe.only_for("System Manager")
    digits = phone_digits(mobile_no)
    if not digits:
        frappe.throw("Enter a valid mobile number.")
    client = gateway()
    result = request(client, "POST", "/pairing-code", body={"phoneNumber": digits})
    return {
        "pairing_code": result.get("pairingCode"),
        "status": result.get("status") or request(client, "GET").get("status"),
    }


@frappe.whitelist(methods=["POST"])
def qr():
    frappe.only_for("System Manager")
    client = gateway()
    result = request(client, "GET", "/qr")
    code = result.get("qrCode") or ""
    if code and not code.startswith("data:image/png;base64,"):
        frappe.throw("WhatsApp did not return a PNG QR code.")
    return {
        "qr_code": code or None,
        "status": result.get("status") or request(client, "GET").get("status"),
    }


@frappe.whitelist(methods=["POST"])
def list_templates():
    frappe.only_for("System Manager")
    return {
        "templates": [
            template_payload(row) for row in request(gateway(), "GET", "/templates")
        ]
    }


@frappe.whitelist(methods=["POST"])
def save_template(
    name: str,
    body: str,
    header: str | None = None,
    footer: str | None = None,
    id: str | None = None,
):
    frappe.only_for("System Manager")
    name, body = name.strip(), body.strip()
    header, footer = (header or "").strip(), (footer or "").strip()
    if (
        not name
        or not body
        or len(name) > 100
        or len(body) > 4096
        or max(len(header), len(footer)) > 1024
    ):
        frappe.throw("Check the template name and text lengths.")
    if name == "login-code" and not any(
        "{{code}}" in part for part in (header, body, footer)
    ):
        frappe.throw("The login-code template must contain {{code}}.")
    client = gateway()
    path = f"/templates/{template_id(id)}" if id else "/templates"
    row = request(
        client,
        "PUT" if id else "POST",
        path,
        body={
            "name": name,
            "body": body,
            "header": header or None,
            "footer": footer or None,
        },
    )
    clear_templates(client)
    return template_payload(row)


@frappe.whitelist(methods=["POST"])
def delete_template(id: str):
    frappe.only_for("System Manager")
    client = gateway()
    request(client, "DELETE", f"/templates/{template_id(id)}")
    clear_templates(client)
    return {"ok": True}


@frappe.whitelist(methods=["POST"])
def send_test(mobile_no: str, text: str):
    frappe.only_for("System Manager")
    if not re.fullmatch(r"\+?[0-9 ()-]+", mobile_no.strip()) or not phone_digits(mobile_no):
        frappe.throw("Enter one valid WhatsApp number.")
    limit_requests("test-message", frappe.session.user, 10, 3600)
    try:
        return gateway().send_text(mobile_no, text)
    except GatewayError as exc:
        frappe.throw(str(exc))


def gateway():
    try:
        return OpenWA()
    except GatewayError as exc:
        frappe.throw(str(exc))


def request(client, method, path="", **kwargs):
    try:
        return client.request(method, path, **kwargs)
    except GatewayError as exc:
        frappe.throw(str(exc))


def template_id(value):
    try:
        return path_id(value)
    except GatewayError as exc:
        frappe.throw(str(exc))


def utc_text(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except TypeError, ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
