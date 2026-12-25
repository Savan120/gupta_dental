from collections import defaultdict

import frappe

from gupta_dental.api.staff import clinic_users
from gupta_dental.install import CLINIC_ROLES, ROLE
from gupta_dental.services.phone import phone_digits, users_by_phone


def execute():
    frappe.db.set_single_value("System Settings", "allow_login_using_mobile_number", 1)
    settings = "Dental OpenWA Settings"
    if frappe.db.get_single_value(settings, "allow_mobile_otp_login") is None:
        frappe.db.set_single_value(settings, "allow_mobile_otp_login", 1)
    clinic = set(clinic_users({ROLE, *CLINIC_ROLES}))
    by_number = defaultdict(list)
    for user in users_by_phone(enabled_only=False):
        if number := phone_digits(user.mobile_no):
            by_number[number].append(user)
    for number, users in by_number.items():
        if not any(row.name in clinic for row in users):
            continue
        if len(users) > 1:
            print("Gupta Dental duplicate mobile numbers; users left unchanged: "
                  + ", ".join(row.name for row in users))
            continue
        row = users[0]
        if row.mobile_no != "+" + number:
            frappe.db.set_value("User", row.name, "mobile_no", "+" + number, update_modified=False)
