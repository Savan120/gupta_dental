import re
from urllib.parse import urlsplit

import frappe
from frappe.model.document import Document
from frappe.utils import cint

SETTINGS = "Dental OpenWA Settings"


class DentalOpenWASettings(Document):
    def validate(self):
        self.gateway_url = (self.gateway_url or "").strip().rstrip("/")
        self.session_id = (self.session_id or "").strip()
        if self.gateway_url:
            self.validate_gateway_url()
        if self.session_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self.session_id):
            frappe.throw("Enter a valid OpenWA session ID.")
        if self.require_whatsapp_otp and not all(self.connection()):
            frappe.throw("Set the gateway URL, session ID, and API key before requiring WhatsApp OTP.")

    def validate_gateway_url(self):
        try:
            url = urlsplit(self.gateway_url)
            valid_port = url.port is None or url.port > 0
        except ValueError:
            frappe.throw("Enter a valid OpenWA gateway URL.")
        loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not url.hostname or not valid_port or url.username is not None or url.path
                or url.query or url.fragment or not (url.scheme == "https" or (loopback and url.scheme == "http"))):
            frappe.throw("Enter the OpenWA HTTPS origin, or loopback HTTP, without a path or credentials.")

    def connection(self):
        return self.gateway_url, self.session_id, self.get_password("api_key", raise_exception=False)


def require_otp():
    return bool(cint(frappe.db.get_single_value(SETTINGS, "require_whatsapp_otp")))


def get_connection():
    return frappe.get_single(SETTINGS).connection()
