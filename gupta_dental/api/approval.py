import frappe
from frappe.utils import now

from gupta_dental.install import CLINIC_ROLES, OWNER_ROLE
from gupta_dental.services.login_details import details
from gupta_dental.services.openwa_client import OpenWA
from gupta_dental.services.phone import phone_digits
from gupta_dental.services.staff_invite import deliver_setup_link

REQUEST = "Dental User Request"
APPROVERS = (OWNER_ROLE, "System Manager")
INTERNAL = object()


def permissions(roles):
    approve = bool(roles.intersection(APPROVERS))
    allowed = CLINIC_ROLES if approve else CLINIC_ROLES[1:] if roles.intersection(CLINIC_ROLES) else ()
    return dict(new_users_need_approval=True, can_approve_users=approve,
                can_add_users=bool(allowed), addable_roles=list(allowed))


def backend_roles(role):
    if role != OWNER_ROLE:
        return [role]

    from frappe.core.doctype.user.user import get_all_roles

    return [name for name in get_all_roles() if name != "Employee"]


def require_approver():
    if not permissions(set(frappe.get_roles()))["can_approve_users"]:
        frappe.throw("You cannot answer this request", frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def get_list(status: str = "pending"):
    require_approver()
    if status not in ("all", "pending", "approved", "rejected"):
        frappe.throw("Invalid status.")
    return {"rows": rows(status)}


def rows(status, name=None, limit=50):
    request = frappe.qb.DocType(REQUEST)
    creator = frappe.qb.DocType("User").as_("creator")
    reviewer = frappe.qb.DocType("User").as_("reviewer")
    fields = "name full_name email mobile_no role setup_link_channel requested_on device location status decided_on"
    query = (frappe.qb.from_(request)
             .left_join(creator).on(request.requested_by == creator.name)
             .left_join(reviewer).on(request.decided_by == reviewer.name)
             .select(*(request[key] for key in fields.split()), creator.full_name.as_("requested_by_name"),
                     reviewer.full_name.as_("decided_by_name")))
    if status != "all":
        query = query.where(request.status == status.title())
    if name:
        query = query.where(request.name == name)
    query = query.orderby(request.requested_on, request.name, order=frappe.qb.desc)
    if limit:
        query = query.limit(limit)
    result = query.run(as_dict=True)
    for row in result:
        row.status = row.status.lower()
        for key in ("requested_on", "decided_on"):
            row[key] = str(row[key] or "")[:19]
        row.decided_by_name = row.decided_by_name or ""
    return result


@frappe.whitelist(methods=["POST"])
def decide(name: str, decision: str):
    require_approver()
    if decision not in ("approve", "reject"):
        frappe.throw("Choose approve or reject.")
    try:
        request = frappe.get_doc(REQUEST, name, for_update=True)
    except frappe.QueryDeadlockError as exc:
        # MariaDB can invalidate the losing transaction's snapshot while it waits.
        if getattr(exc.__cause__, "args", ())[:1] != (1020,):
            raise
        frappe.db.rollback()
        require_approver()
        request = frappe.get_doc(REQUEST, name, for_update=True)
    if request.status != "Pending":
        return {"status": request.status.lower(), "already": True,
                "decided_by_name": frappe.db.get_value("User", request.decided_by, "full_name") or ""}
    user = frappe.get_doc("User", request.user, for_update=True)
    approve = decision == "approve"
    user.flags.dental_action = INTERNAL
    user.enabled = int(approve)
    user.send_welcome_email = 0
    user.set("roles", [r for r in user.roles if r.role not in CLINIC_ROLES])
    if approve:
        if request.role == OWNER_ROLE:
            user.set("roles", [])
        for role in backend_roles(request.role):
            user.append("roles", {"role": role})
    else:
        user.api_key = user.api_secret = user.reset_password_key = ""
    user.save(ignore_permissions=True)
    status = "Approved" if approve else "Rejected"
    frappe.db.set_value(REQUEST, name, dict(status=status, decided_by=frappe.session.user, decided_on=now()))
    if not approve:
        from frappe.utils.password import delete_all_passwords_for

        delete_all_passwords_for("User", user.name)
        return {"status": "rejected"}
    channel = request.setup_link_channel
    setup = None
    if channel != "manual":
        frappe.enqueue(deliver_setup_link, user_id=user.name, channel=channel,
                       enqueue_after_commit=True, queue="short")
        setup = {"status": "queued", "channel": channel}
    return {"status": "approved", "setup_link": setup}


def latest(user):
    return frappe.db.get_value(REQUEST, {"user": user}, "status", order_by="creation desc, name desc")


def guard_login(login_manager):
    if login_manager.user not in frappe.STANDARD_USERS and latest(login_manager.user) in ("Pending", "Rejected"):
        frappe.throw("Account unavailable.", frappe.AuthenticationError)


def guard_user(doc, method):
    if doc.name in frappe.STANDARD_USERS:
        return
    if not doc.is_new() and doc.flags.dental_action is not INTERNAL:
        if latest(doc.name) in ("Pending", "Rejected"):
            frappe.throw("This request must be approved first.", frappe.PermissionError)

    previous = doc.get_doc_before_save()
    if doc.mobile_no and (not previous or previous.mobile_no != doc.mobile_no or not doc.phone):
        doc.phone = doc.mobile_no
    elif not doc.mobile_no and previous and doc.phone == previous.mobile_no and doc.phone:
        doc.phone = ""


def create_request(user, role, channel):
    request = frappe.get_doc(doctype=REQUEST, user=user.name, email=user.email, full_name=user.full_name,
                             mobile_no=user.mobile_no, role=role, setup_link_channel=channel,
                             status="Pending", requested_by=frappe.session.user, requested_on=now(),
                             **details())
    request.flags.dental_action = INTERNAL
    request.insert(ignore_permissions=True)
    frappe.enqueue(notify, name=request.name, enqueue_after_commit=True, queue="short")
    return {"name": user.name, "approval": {"name": request.name, "status": "pending"}}


def notify(name):
    requests = rows("all", name)
    if not requests or requests[0].status != "pending":
        return
    row = requests[0]
    user = frappe.qb.DocType("User")
    role = frappe.qb.DocType("Has Role")
    recipients = (frappe.qb.from_(user).join(role).on((role.parent == user.name) & (role.parenttype == "User"))
                  .where((user.enabled == 1) & role.role.isin(APPROVERS) & (user.mobile_no != ""))
                  .select(user.name, user.mobile_no).distinct().run(as_dict=True))
    message = (f"New user request at Gupta Dental\n{row.full_name}, {row.role.removeprefix('Dental Clinic ')}\n"
               f"Added by: {row.requested_by_name}\nPhone: {row.device}\nNear (approximate): {row.location}\n"
               f"Answer Yes or No: https://guptadental.duckdns.org/user-approval?request={name}")
    for recipient in recipients:
        try:
            OpenWA().send_text(phone_digits(recipient.mobile_no), message)
        except Exception:
            frappe.logger("gupta_dental").warning("Approval notification failed for request %s", name)
