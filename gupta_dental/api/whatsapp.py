import re
import secrets

import frappe
import requests
from gupta_dental.gupta_dental.doctype.dental_openwa_settings.dental_openwa_settings import SETTINGS, get_connection

from .auth import authenticate_staff, issue_token, validate_staff
from .utils import patient_doc

CHALLENGE_TTL = 300


@frappe.whitelist(methods=["GET", "POST"])
def get_settings():
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    doc.check_permission("read")
    return settings_payload(doc)


@frappe.whitelist(methods=["POST"])
def save_settings(gateway_url: str, session_id: str, require_whatsapp_otp: bool, api_key: str | None = None):
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    doc.check_permission("write")
    doc.gateway_url = gateway_url
    doc.session_id = session_id
    doc.require_whatsapp_otp = int(require_whatsapp_otp)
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
        "has_api_key": bool(key),
        "configured": bool(url and session and key),
    }


@frappe.whitelist(allow_guest=True, methods=["POST"])
def request_otp(usr: str, pwd: str):
    user = authenticate_staff(usr, pwd)
    number = frappe.db.get_value("User", user, "mobile_no")
    if not number:
        frappe.throw("Ask your administrator to set your WhatsApp number.")
    cooldown = f"dental-otp:cooldown:{user}"
    with frappe.cache.lock(frappe.cache.make_key(cooldown + ":lock"), timeout=25, blocking_timeout=3):
        if frappe.cache.get_value(cooldown, use_local_cache=False):
            frappe.throw("Wait 60 seconds before requesting another code.")
        frappe.cache.set_value(cooldown, 1, expires_in_sec=60)
        active = f"dental-otp:active:{user}"
        old = frappe.cache.get_value(active, use_local_cache=False)
        if old:
            frappe.cache.delete_value(f"dental-otp:challenge:{old}")
        challenge = secrets.token_urlsafe(32)
        code = f"{secrets.randbelow(1_000_000):06d}"
        send_text(number, f"Your Gupta Dental sign-in code is {code}. It expires in 5 minutes.")
        frappe.cache.set_value(f"dental-otp:challenge:{challenge}", (user, code, 5), expires_in_sec=CHALLENGE_TTL)
        frappe.cache.set_value(active, challenge, expires_in_sec=CHALLENGE_TTL)
    return {"challenge": challenge, "expires_in": CHALLENGE_TTL, "resend_after": 60}


@frappe.whitelist(allow_guest=True, methods=["POST"])
def verify_otp(challenge: str, code: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge) or not re.fullmatch(r"[0-9]{6}", code):
        frappe.throw("Invalid or expired code.", frappe.AuthenticationError)
    key = f"dental-otp:challenge:{challenge}"
    cache_key = frappe.cache.make_key(key)
    with frappe.cache.lock(frappe.cache.make_key(key + ":lock"), timeout=15, blocking_timeout=5):
        saved = frappe.cache.get_value(key, use_local_cache=False)
        if saved:
            user, expected, attempts = saved
            active = frappe.cache.get_value(f"dental-otp:active:{user}", use_local_cache=False)
            if active == challenge and secrets.compare_digest(expected, code):
                frappe.cache.delete_value(key)
                validate_staff(user)
                return issue_token(user)
            if attempts <= 1 or active != challenge:
                frappe.cache.delete_value(key)
            elif (remaining := frappe.cache.pttl(cache_key)) >= 1000:
                frappe.cache.set_value(key, (user, expected, attempts - 1), expires_in_sec=remaining // 1000)
            else:
                frappe.cache.delete_value(key)
    frappe.throw("Invalid or expired code.", frappe.AuthenticationError)


@frappe.whitelist(methods=["POST"])
def send_patient_message(patient: str, text: str):
    doc = patient_doc(patient)
    number = doc.whatsapp_number or doc.phone
    if not number:
        frappe.throw("This patient has no WhatsApp number.")
    return send_text(number, text)


def send_text(number, text):
    url, session, key = get_connection()
    if not url or not session or not key or not re.fullmatch(r"[A-Za-z0-9_-]+", session):
        frappe.throw("WhatsApp is unavailable. Contact your administrator.")
    if not text.strip() or len(text) > 4096:
        frappe.throw("Enter a message between 1 and 4096 characters.")
    digits = re.sub(r"[^0-9]", "", number)
    if len(digits) == 10 and not number.strip().startswith("+"):
        digits = "91" + digits
    if not re.fullmatch(r"[1-9][0-9]{7,14}", digits):
        frappe.throw("Set a valid WhatsApp number with its country code.")
    try:
        response = requests.post(
            f"{url.rstrip('/')}/api/sessions/{session}/messages/send-text",
            headers={"X-API-Key": key}, json={"chatId": f"{digits}@c.us", "text": text},
            timeout=(3, 10), allow_redirects=False,
        )
        if 200 <= response.status_code < 300:
            return {"submitted": True}
    except requests.RequestException:
        pass
    frappe.throw("WhatsApp could not accept the message. Try again or contact your administrator.")
