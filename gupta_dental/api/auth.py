import frappe
from gupta_dental.api import approval
from gupta_dental.services import login_details
from frappe.auth import LoginManager, validate_ip_address
from frappe.twofactor import should_run_2fa

from gupta_dental.install import CLINIC_ROLES, ROLE, REPORT_ROLES, OWNER_ROLE
from gupta_dental.gupta_dental.doctype.dental_openwa_settings.dental_openwa_settings import require_otp
from gupta_dental.services.phone import find_mobile_user, looks_like_phone, phone_digits


@frappe.whitelist(allow_guest=True, methods=["POST"])
def login(usr: str, pwd: str):
    if require_otp():
        frappe.throw("Use WhatsApp OTP verification to sign in.", frappe.AuthenticationError)
    return issue_token(authenticate_staff(usr, pwd))


def authenticate_staff(usr, pwd):
    if frappe.get_system_settings("disable_user_pass_login"):
        frappe.throw("Password login is disabled.", frappe.AuthenticationError)
    manager = LoginManager.__new__(LoginManager)
    manager.run_trigger("before_login")
    if looks_like_phone(usr):
        usr = find_mobile_user(phone_digits(usr))
        if not usr:
            frappe.throw("Invalid login credentials.", frappe.AuthenticationError)
    try:
        manager.authenticate(usr, pwd)
    except frappe.AuthenticationError:
        if frappe.local.response.get("message") == "User disabled or missing" and approval.latest(usr) == "Pending":
            frappe.throw("Your account is waiting for approval", frappe.AuthenticationError)
        raise
    validate_staff(manager.user, check_hours=True)
    if manager.force_user_to_reset_password():
        frappe.throw("Reset your password in Desk first.", frappe.AuthenticationError)
    return manager.user


def validate_staff(user, *, check_hours=False):
    if approval.latest(user) == "Pending":
        frappe.throw("Your account is waiting for approval", frappe.AuthenticationError)
    if should_run_2fa(user):
        frappe.throw("Two-factor login is on.", frappe.AuthenticationError)
    if not frappe.db.get_value("User", user, "enabled") or not set((ROLE, "System Manager", *CLINIC_ROLES)).intersection(frappe.get_roles(user)):
        frappe.throw("Give this user the role Dental Clinic User", frappe.PermissionError)
    validate_ip_address(user)
    if check_hours:
        manager = LoginManager.__new__(LoginManager)
        manager.user = user
        manager.validate_hour()


def issue_token(name):
    user = frappe.get_doc("User", name, for_update=True)
    if not user.enabled:
        frappe.throw("Account unavailable.", frappe.AuthenticationError)
    login_details.record(name)
    secret = user.get_password("api_secret", raise_exception=False)
    if not user.api_key or not secret:
        user.api_key = user.api_key or frappe.generate_hash(length=32)
        secret = frappe.generate_hash(length=48)
        user.api_secret = secret
        user.save(ignore_permissions=True)
    return {"user": user.name, "full_name": user.full_name, "api_key": user.api_key,
            "api_secret": secret, "token": f"{user.api_key}:{secret}", **access_for(user.name)}


@frappe.whitelist(methods=["GET", "POST"])
def access():
    if frappe.session.user != "Administrator" and not set((ROLE, "System Manager", *CLINIC_ROLES)).intersection(frappe.get_roles()):
        frappe.throw("Clinic access is required.", frappe.PermissionError)
    return access_for(frappe.session.user)


def access_for(user):
    roles = set(frappe.get_roles(user))
    reports = user == "Administrator" or bool(roles.intersection(REPORT_ROLES))
    return {
        **approval.permissions(roles),
        "roles": [OWNER_ROLE] if OWNER_ROLE in roles and user != "Administrator" else sorted(roles.intersection(CLINIC_ROLES)),
        "can_manage_staff": user == "Administrator" or OWNER_ROLE in roles,
        "can_view_cash_flow": reports,
        "can_manage_excel": reports,
        "can_manage_drive": reports,
        "can_manage_openwa": "System Manager" in roles or user == "Administrator",
    }
