import frappe
from frappe.model.document import Document


class DentalUserRequest(Document):
    def validate(self):
        from gupta_dental.api.approval import INTERNAL

        if not self.is_new() or self.flags.dental_action is not INTERNAL:
            frappe.throw("Use the approval API.", frappe.PermissionError)

    def on_trash(self):
        frappe.throw("Approval records cannot be deleted.", frappe.PermissionError)
