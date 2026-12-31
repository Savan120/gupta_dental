import frappe
from frappe.utils import validate_email_address

from gupta_dental.install import CLINIC_ROLES, MANAGER_ROLE, OWNER_ROLE, ROLE
from gupta_dental.services.phone import phone_digits, users_by_phone
from gupta_dental.services.staff_invite import CHANNELS, validate_setup_link
from gupta_dental.api import approval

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
    login = frappe.db.get_value("Dental Login Detail", name, ["last_login_on", "device", "location"], as_dict=True) or {}
    result.update(last_login_on=str(login.get("last_login_on") or "")[:19],
                  last_login_device=login.get("device") or "", last_login_location=login.get("location") or "")
    result["editable"] = can_edit(user)
    return result


@frappe.whitelist(methods=["POST"])
def save_user(email: str, first_name: str, roles: list[str], last_name: str = "",
              mobile_no: str = "", enabled: bool = True, password: str | None = None,
              setup_link_channel: str = "manual"):
    access = approval.permissions(set(frappe.get_roles()))
    requested = set(roles)
    if len(requested) != 1 or not requested.issubset(access["addable_roles"]):
        frappe.throw("You cannot request this role.", frappe.PermissionError)
    if setup_link_channel not in CHANNELS:
        frappe.throw("Choose manual password, email, WhatsApp, or both.")
    invite = setup_link_channel != "manual"
    email = email.strip().lower()
    if validate_email_address(email, throw=True) != email:
        frappe.throw("Enter a single email address.")
    if not first_name.strip():
        frappe.throw("First name is required.")
    user = frappe.get_doc("User", email, for_update=True) if frappe.db.exists("User", email) else None
    status = approval.latest(email) if user else None
    retry = status == "Rejected" and not frappe.db.exists(approval.REQUEST, {"user": email, "status": "Approved"})
    creating = not user or retry
    if not creating:
        if status in ("Pending", "Rejected"):
            frappe.throw("This request must be approved first.", frappe.PermissionError)
        if not access["can_approve_users"] or not can_edit(user):
            frappe.throw("You cannot change this existing account.", frappe.PermissionError)
        frappe.only_for(OWNER_ROLE)
        if invite or password:
            frappe.throw("Use ERPNext Desk to reset an existing user's password.")
    else:
        if not invite and not access["can_approve_users"]:
            frappe.throw("Only an owner or administrator can set a password.", frappe.PermissionError)
        if invite and password:
            frappe.throw("Clear the initial password when sending a setup link.")
        if not invite and not password:
            frappe.throw("An initial password is required.")
        if not user:
            user = frappe.new_doc("User")
            user.update({"email": email, "user_type": "System User"})
        user.send_welcome_email = 0
        user.flags.dental_action = approval.INTERNAL
    number = phone_digits(mobile_no)
    if mobile_no.strip() and not number:
        frappe.throw("Enter a valid mobile number.")
    if number:
        frappe.db.get_value("Role", ROLE, "name", for_update=True)
    if number and any(row.name != email and phone_digits(row.mobile_no) == number for row in users_by_phone()):
        frappe.throw("This mobile number is assigned to another enabled user.")
    if invite:
        validate_setup_link(setup_link_channel, enabled, number)
    user.update({
        "first_name": first_name.strip(), "last_name": last_name.strip(),
        "mobile_no": "+" + number if number else "", "enabled": 0 if creating else int(enabled),
    })
    if password:
        user.new_password = password
    user.set("roles", [] if creating else [{"role": role} for role in approval.backend_roles(roles[0])])
    # Owners can change clinic-only accounts without permission to manage ERPNext users.
    user.save(ignore_permissions=True)
    if creating:
        return approval.create_request(user, roles[0], setup_link_channel)
    return user_payload(user)


def can_edit(user):
    roles = {row.role for row in user.roles}
    return (user.name not in {*frappe.STANDARD_USERS, frappe.session.user}
            and bool(roles.intersection(MANAGED_ROLES)) and (roles <= MANAGED_ROLES
                or (OWNER_ROLE in roles and roles == set(approval.backend_roles(OWNER_ROLE))))
            and not user.role_profile_name and not user.role_profiles)


def user_payload(user):
    return {**{field: user.get(field) for field in FIELDS},
            "roles": [OWNER_ROLE] if any(row.role == OWNER_ROLE for row in user.roles) else sorted(
                row.role for row in user.roles if row.role in MANAGED_ROLES)}


def clinic_users(roles):
    return frappe.get_all("Has Role", filters={"parenttype": "User", "parentfield": "roles",
                                                 "role": ["in", sorted(roles)]},
                          pluck="parent", distinct=True)
