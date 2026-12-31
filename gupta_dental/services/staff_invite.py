from urllib.parse import parse_qs, urlsplit

import frappe
from frappe.utils import get_url

from gupta_dental.install import CLINIC_ROLES
from gupta_dental.services.openwa_client import GatewayError, OpenWA
from gupta_dental.services.phone import phone_digits, users_by_phone

CHANNELS = {"manual", "email", "whatsapp", "both"}
WHATSAPP_CHANNELS = {"whatsapp", "both"}
EMAIL_CHANNELS = {"email", "both"}


def validate_setup_link(channel, enabled, number):
    if not enabled:
        frappe.throw("Enable the user before sending a password setup link.")
    if channel in WHATSAPP_CHANNELS:
        if not number:
            frappe.throw("Enter a valid WhatsApp mobile number.")
        try:
            OpenWA()
        except GatewayError:
            frappe.throw("Configure OpenWA before sending a WhatsApp setup link.")
    if urlsplit(get_url("/", allow_header_override=False)).scheme != "https":
        frappe.throw("Set the clinic's public HTTPS address before sending password setup links.")


def deliver_setup_link(user_id, channel):
    if channel not in CHANNELS - {"manual"} or user_id in frappe.STANDARD_USERS:
        return
    user = frappe.get_doc("User", user_id, for_update=True)
    if not user.enabled or not set(CLINIC_ROLES).intersection(frappe.get_roles(user_id)):
        return
    number = phone_digits(user.mobile_no)
    if channel in WHATSAPP_CHANNELS and number:
        matches = [row for row in users_by_phone() if phone_digits(row.mobile_no) == number]
        if len(matches) != 1 or matches[0].name != user_id:
            number = None
    if channel == "whatsapp" and not number:
        frappe.logger("gupta_dental").warning("WhatsApp setup link skipped: mobile number is missing or shared.")
        return
    user.validate_reset_password()
    link = user._reset_password(send_email=False)
    if urlsplit(link).scheme != "https":
        frappe.db.rollback()
        frappe.logger("gupta_dental").warning("Staff setup link skipped: the clinic URL is not HTTPS.")
        return
    parts = urlsplit(link)
    key = parse_qs(parts.query)["key"][0]
    link = parts._replace(path="/staff-password", query="", fragment=key).geturl()
    # Make the reset token available before either external delivery starts.
    frappe.db.commit()
    if channel in EMAIL_CHANNELS:
        try:
            user.password_reset_mail(link)
        except Exception:
            frappe.logger("gupta_dental").warning("Staff setup link email failed.")
    if channel in WHATSAPP_CHANNELS:
        if not number:
            frappe.logger("gupta_dental").warning("WhatsApp setup link skipped: mobile number is missing or shared.")
            return
        try:
            OpenWA().send_text("+" + number, f"Gupta Dental: set your staff account password.\n\n{link}\n\nDo not share this link.")
        except Exception:
            frappe.logger("gupta_dental").warning("Staff setup link WhatsApp delivery failed.")


@frappe.whitelist(allow_guest=True, methods=["POST"])
def set_staff_password(key: str, new_password: str):
    from frappe.core.doctype.user.user import update_password
    from frappe.utils.data import sha256_hash

    user = frappe.db.get_value("User", {"reset_password_key": sha256_hash(key), "enabled": 1})
    if not user or user in frappe.STANDARD_USERS or not set(CLINIC_ROLES).intersection(frappe.get_roles(user)):
        frappe.local.response.http_status_code = 410
        return "Invalid staff setup link. Request a new invitation."

    # Frappe checks expiry and password policy, consumes the key and may sign in the browser.
    result = update_password(new_password=new_password, key=key)
    if frappe.local.response.get("http_status_code") == 410:
        return result
    if frappe.session.user == user:
        frappe.local.login_manager.logout()
    return True
