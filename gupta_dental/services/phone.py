import re

import frappe

from gupta_dental.install import CLINIC_ROLES, ROLE


def phone_digits(value):
    value = (value or "").strip()
    digits = re.sub(r"[^0-9]", "", value)
    if digits.startswith("00"):
        digits = digits[2:]
        value = "+" + digits
    if not value.startswith("+"):
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10:
            digits = "91" + digits
    return digits if re.fullmatch(r"[1-9][0-9]{7,14}", digits) else None


def looks_like_phone(value):
    return bool(
        re.fullmatch(r"[+0-9 ()-]+", value.strip()) and re.search(r"[0-9]", value)
    )


def users_by_phone(enabled_only=True):
    filters = {"mobile_no": ["is", "set"]}
    if enabled_only:
        filters["enabled"] = 1
    return frappe.get_all("User", filters=filters, fields=["name", "mobile_no"])


def find_mobile_user(number, *, log_duplicates=False):
    if not number:
        return None
    matches = [row for row in users_by_phone() if phone_digits(row.mobile_no) == number]
    if len(matches) > 1 and log_duplicates:
        frappe.log_error(
            title="Gupta Dental mobile OTP",
            message="Multiple enabled users share a mobile number.",
        )
    if len(matches) != 1:
        return None
    row = matches[0]
    if row.name in frappe.STANDARD_USERS:
        return None
    if not set((ROLE, *CLINIC_ROLES)).intersection(frappe.get_roles(row.name)):
        return None
    return row.name
