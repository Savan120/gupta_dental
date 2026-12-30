import frappe

from gupta_dental.api import approval


def approve_fixture(user):
    name = frappe.db.get_value(approval.REQUEST, {"user": user.name, "status": "Pending"})
    approval.decide(name, "approve")
    return user.reload()
