import re
from urllib.parse import quote

import frappe

from gupta_dental.services.phone import phone_digits


def guest_home(user):
    if user == "Guest":
        return "home"


def public_context(context):
    settings = frappe.get_single("Dental Clinic Settings")
    phone = (settings.phone or "").strip()
    digits = phone_digits(phone)
    email = (settings.contact_email or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email):
        email = ""
    name = (settings.clinic_name or "").strip()
    context.clinic_name = name if name and name.casefold() != "dental clinic" else "Gupta Dental Clinic & Implant Center"
    context.phone = phone if digits else ""
    context.phone_url = f"tel:+{digits}" if digits else ""
    context.address = (settings.address or "").strip()
    context.contact_email = email
    context.email_url = f"mailto:{quote(email, safe='@')}" if email else ""
    context.google_site_verification = frappe.conf.get("google_site_verification")
    context.no_cache = 1
    return context
