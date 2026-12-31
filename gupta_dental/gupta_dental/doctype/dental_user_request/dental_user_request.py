import frappe
from frappe.model.document import Document


class DentalUserRequest(Document):
    def validate(self):
        from gupta_dental.api.approval import INTERNAL

        if not self.is_new() or self.flags.dental_action is not INTERNAL:
            frappe.throw("Use the approval API.", frappe.PermissionError)

    def on_trash(self):
        if frappe.session.user != "Administrator":
            frappe.throw("Only Administrator can delete approval records.", frappe.PermissionError)
