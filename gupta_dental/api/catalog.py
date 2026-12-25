import frappe
from frappe.utils import flt

from .utils import check


@frappe.whitelist(methods=["GET", "POST"])
def get_catalog():
    check()
    clinic = frappe.get_single("Dental Clinic Settings")
    clinic.check_permission("read")
    return {
        "treatments": frappe.get_list(
            "Dental Treatment", filters={"disabled": 0},
            fields=["name", "treatment_name", "category", "default_rate"], order_by="treatment_name",
            limit_page_length=0,
        ),
        "medicines": frappe.get_all(
            "Item", filters={"item_group": "Medicine", "disabled": 0},
            fields=["name", "item_name", "standard_rate"], order_by="item_name",
        ),
        "clinic": {field: clinic.get(field) for field in ("clinic_name", "phone", "address", "upi_id")},
    }


@frappe.whitelist(methods=["POST"])
def save_treatment(treatment_name: str, category: str = "", default_rate: float = 0, disabled: int = 0):
    check()
    if flt(default_rate) < 0:
        frappe.throw("Treatment rate cannot be negative.")
    name = frappe.db.exists("Dental Treatment", treatment_name)
    doc = frappe.get_doc("Dental Treatment", name) if name else frappe.new_doc("Dental Treatment")
    doc.update(dict(treatment_name=treatment_name, category=category, default_rate=default_rate, disabled=disabled))
    doc.save()
    return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def add_medicine(item_name: str):
    check()
    item_name = item_name.strip()
    if not item_name:
        frappe.throw("Medicine name is required.")
    existing = frappe.db.get_value("Item", {"item_code": item_name, "item_group": "Medicine"},
                                   ["name", "item_name", "standard_rate"], as_dict=True)
    if existing:
        return existing
    uom = frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos"
    # The clinic role may create Medicine records through this limited endpoint.
    doc = frappe.get_doc(doctype="Item", item_code=item_name, item_name=item_name,
                         item_group="Medicine", stock_uom=uom, is_stock_item=0)
    doc.insert(ignore_permissions=True)
    return {"name": doc.name, "item_name": doc.item_name, "standard_rate": doc.standard_rate}
