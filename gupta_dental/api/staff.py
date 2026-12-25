import secrets

import frappe
from frappe.utils import validate_email_address

from gupta_dental.install import CLINIC_ROLES, MANAGER_ROLE, OWNER_ROLE, ROLE
from gupta_dental.services.phone import phone_digits, users_by_phone
from gupta_dental.services.staff_invite import CHANNELS, deliver_setup_link, validate_setup_link

FIELDS = ("name", "email", "first_name", "last_name", "full_name", "mobile_no", "enabled")
ASSIGNABLE_ROLES = set(CLINIC_ROLES)
MANAGED_ROLES = {ROLE, MANAGER_ROLE, *CLINIC_ROLES}


@frappe.whitelist(methods=["GET", "POST"])
def list_users(search: str = "", start: int = 0, limit: int = 30):
    frappe.only_for(OWNER_ROLE)
    users = clinic_users(MANAGED_ROLES)
    return {
        "roles": sorted(ASSIGNABLE_ROLES),
        "users": frappe.get_all(
            "User", filters={"name": ["in", users]}, fields=list(FIELDS),
            or_filters={"full_name": ["like", f"%{search}%"], "email": ["like", f"%{search}%"]} if search else None,
            order_by="full_name asc, name asc", start=max(0, start), limit=max(1, min(limit, 100)),
        ) if users else [],
    }


@frappe.whitelist(methods=["GET", "POST"])
def get_user(name: str):
    frappe.only_for(OWNER_ROLE)
    user = frappe.get_doc("User", name)
    roles = {row.role for row in user.roles}
    if not roles.intersection(MANAGED_ROLES):
        frappe.throw("This account is outside Gupta Dental.", frappe.PermissionError)
    result = user_payload(user)
    result["editable"] = can_edit(user)
    return result


@frappe.whitelist(methods=["POST"])
def save_user(email: str, first_name: str, roles: list[str], last_name: str = "",
              mobile_no: str = "", enabled: bool = True, password: str | None = None,
              setup_link_channel: str = "manual"):
    frappe.only_for(OWNER_ROLE)
    requested = set(roles)
    if len(requested) != 1 or not requested <= ASSIGNABLE_ROLES:
        frappe.throw("Select one clinic role: Owner, Doctor or Staff.")
    if setup_link_channel not in CHANNELS:
        frappe.throw("Choose manual password, email, WhatsApp, or both.")
    invite = setup_link_channel != "manual"
    email = email.strip().lower()
    if validate_email_address(email, throw=True) != email:
        frappe.throw("Enter a single email address.")
    if not first_name.strip():
        frappe.throw("First name is required.")
    user = frappe.get_doc("User", email, for_update=True) if frappe.db.exists("User", email) else None
    if user and not can_edit(user):
        frappe.throw("Manage this account in ERPNext Desk.", frappe.PermissionError)
    if user and invite:
        frappe.throw("Send a setup link only when creating a new staff user.")
    if not user:
        if invite and password:
            frappe.throw("Clear the initial password when sending a setup link.")
        if not invite and not password:
            frappe.throw("An initial password is required.")
        user = frappe.new_doc("User")
        user.update({"email": email, "send_welcome_email": 0, "user_type": "System User"})
    elif password:
        frappe.throw("Use ERPNext Desk to reset an existing user's password.")
    number = phone_digits(mobile_no)
    if mobile_no.strip() and not number:
        frappe.throw("Enter a valid mobile number.")
    if number:
        frappe.db.get_value("Role", ROLE, "name", for_update=True)
    if number and any(row.name != email and phone_digits(row.mobile_no) == number for row in users_by_phone()):
        frappe.throw("This mobile number is assigned to another enabled user.")
    if invite:
        validate_setup_link(setup_link_channel, enabled, number)
        password = secrets.token_urlsafe(32) + "Aa1!"
    user.update({
        "first_name": first_name.strip(), "last_name": last_name.strip(),
        "mobile_no": "+" + number if number else "", "enabled": int(enabled),
    })
    if password:
        user.new_password = password
    user.set("roles", [{"role": role} for role in sorted(requested)])
    # Owners can change clinic-only accounts without permission to manage ERPNext users.
    user.save(ignore_permissions=True)
    result = user_payload(user)
    if invite:
        frappe.enqueue(deliver_setup_link, user_id=user.name, channel=setup_link_channel,
                       enqueue_after_commit=True, queue="short")
        result["setup_link"] = {"channel": setup_link_channel, "status": "queued"}
    return result


def can_edit(user):
    roles = {row.role for row in user.roles}
    return (user.name not in {*frappe.STANDARD_USERS, frappe.session.user}
            and bool(roles.intersection(MANAGED_ROLES)) and roles <= MANAGED_ROLES
            and not user.role_profile_name and not user.role_profiles)


def user_payload(user):
    return {**{field: user.get(field) for field in FIELDS},
            "roles": sorted(row.role for row in user.roles if row.role in MANAGED_ROLES)}


def clinic_users(roles):
    return frappe.get_all("Has Role", filters={"parenttype": "User", "parentfield": "roles",
                                                 "role": ["in", sorted(roles)]},
                          pluck="parent", distinct=True)
