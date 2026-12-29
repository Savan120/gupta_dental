import frappe
from frappe.model.document import Document


class DentalTreatment(Document):
    def validate(self):
        items = {row.item for row in self.medicines}
        if items:
            active = frappe.get_all("Item", filters={"name": ["in", list(items)], "disabled": 0}, pluck="name")
            if items.difference(active):
                frappe.throw("Select an active Item for each medicine.")
