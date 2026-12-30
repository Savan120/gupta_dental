from urllib.parse import quote

import frappe

from gupta_dental.website import public_context
from gupta_dental.api.approval import permissions, rows

no_cache = 1


def get_context(context):
    context.no_cache = 1
    name = frappe.form_dict.get("request")
    if frappe.session.user == "Guest":
        target = "/user-approval" + ("?request=" + quote(name, safe="") if name else "")
        frappe.local.flags.redirect_location = "/login?redirect-to=" + quote(target, safe="")
        raise frappe.Redirect
    public_context(context)
    context.allowed = permissions(set(frappe.get_roles()))["can_approve_users"]
    if context.allowed:
        context.requests = rows("all" if name else "pending", name, limit=None)
        context.token = frappe.sessions.get_csrf_token()
