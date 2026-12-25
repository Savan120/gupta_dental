import frappe
from frappe.utils import cint

from gupta_dental.gupta_dental.doctype.dental_openwa_settings.dental_openwa_settings import SETTINGS
from gupta_dental.services import otp
from gupta_dental.services.openwa_client import GatewayError, OpenWA, cached_templates
from gupta_dental.services.phone import find_mobile_user, phone_digits

from .auth import authenticate_staff, issue_token, validate_staff
from .utils import check, patient_doc

CLINIC_TEMPLATES = ("receipt", "payment-reminder", "appointment-reminder")


@frappe.whitelist(methods=["POST"])
def get_settings():
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    doc.check_permission("read")
    return settings_payload(doc)


@frappe.whitelist(methods=["POST"])
def save_settings(gateway_url: str, session_id: str, require_whatsapp_otp: bool, api_key: str | None = None,
                  allow_mobile_otp_login: bool | None = None):
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    doc.check_permission("write")
    doc.gateway_url = gateway_url
    doc.session_id = session_id
    doc.require_whatsapp_otp = int(require_whatsapp_otp)
    if allow_mobile_otp_login is not None:
        doc.allow_mobile_otp_login = int(allow_mobile_otp_login)
    if api_key and api_key.strip():
        doc.api_key = api_key.strip()
    doc.save()
    return settings_payload(doc)


def settings_payload(doc):
    url, session, key = doc.connection()
    return {
        "gateway_url": url or "",
        "session_id": session or "",
        "require_whatsapp_otp": bool(doc.require_whatsapp_otp),
        "allow_mobile_otp_login": bool(doc.allow_mobile_otp_login),
        "has_api_key": bool(key),
        "configured": bool(url and session and key),
    }


@frappe.whitelist(allow_guest=True, methods=["POST"])
def request_otp(usr: str, pwd: str):
    user = authenticate_staff(usr, pwd)
    number = frappe.db.get_value("User", user, "mobile_no")
    if not number:
        frappe.throw("Ask your administrator to set your WhatsApp number.")
    try:
        return otp.issue_challenge(OpenWA(), user, number)
    except GatewayError as exc:
        frappe.throw(str(exc))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def request_login_otp(mobile_no: str):
    if not mobile_otp_enabled():
        frappe.throw("Mobile OTP login is turned off. Use your password.")
    number = phone_digits(mobile_no)
    identity = number or "invalid"
    otp.limit_requests("mobile-ip", frappe.local.request_ip or "unknown", 20, 3600)
    otp.limit_requests("mobile-number-minute", identity, 1, 60)
    otp.limit_requests("mobile-number-hour", identity, 5, 3600)
    try:
        client = OpenWA()
        if client.request("GET").get("status") != "ready":
            raise GatewayError
    except GatewayError:
        frappe.throw("WhatsApp is not connected. Use your password.")
    user = find_mobile_user(number, log_duplicates=True)
    if user:
        try:
            validate_staff(user, check_hours=True)
        except (frappe.AuthenticationError, frappe.PermissionError):
            user = None
    return otp.queue_mobile_challenge(user, number)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def verify_otp(challenge: str, code: str):
    match = otp.consume_challenge(challenge, code)
    if not match or (match[1] and not mobile_otp_enabled()):
        frappe.throw("Invalid or expired code.", frappe.AuthenticationError)
    validate_staff(match[0], check_hours=True)
    return issue_token(match[0])


@frappe.whitelist(methods=["POST"])
def message_templates():
    check()
    rows = cached_templates()
    return {name: {field: rows[name].get(field) for field in ("header", "body", "footer")}
            for name in CLINIC_TEMPLATES if name in rows}


def mobile_otp_enabled():
    return bool(cint(frappe.db.get_single_value(SETTINGS, "allow_mobile_otp_login")))


@frappe.whitelist(methods=["POST"])
def send_patient_message(patient: str, text: str):
    doc = patient_doc(patient)
    number = doc.whatsapp_number or doc.phone
    if not number:
        frappe.throw("This patient has no WhatsApp number.")
    return send_text(number, text)


def send_text(number, text):
    try:
        return OpenWA().send_text(number, text)
    except GatewayError as exc:
        frappe.throw(str(exc))
