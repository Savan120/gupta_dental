import frappe
from frappe.utils import flt

from .utils import check, pick


@frappe.whitelist(methods=["GET", "POST"])
def get_catalog():
    check()
    clinic = frappe.get_single("Dental Clinic Settings")
    clinic.check_permission("read")
    treatments = frappe.get_list(
        "Dental Treatment", filters={"disabled": 0},
        fields=["name", "treatment_name", "category", "default_rate"], order_by="treatment_name",
        limit=0,
    )
    by_name = {row.name: row for row in treatments}
    for row in treatments:
        row.medicines = []
    if by_name:
        for line in frappe.get_all(
            "Dental Treatment Medicine",
            filters={"parenttype": "Dental Treatment", "parent": ["in", list(by_name)]},
            fields=["parent", "item", "item.item_name as item_name", "dosage", "days"],
            order_by="idx asc",
        ):
            by_name[line.pop("parent")].medicines.append(line)
    return {
        "treatments": treatments,
        "medicines": frappe.get_all(
            "Item", filters={"item_group": "Medicine", "disabled": 0},
            fields=["name", "item_name", "standard_rate"], order_by="item_name",
        ),
        "clinic": {field: clinic.get(field) for field in ("clinic_name", "phone", "address", "upi_id")},
    }


@frappe.whitelist(methods=["POST"])
def save_treatment(treatment_name: str, category: str = "", default_rate: float = 0, disabled: int = 0,
                   medicines: list | None = None):
    check()
    if flt(default_rate) < 0:
        frappe.throw("Treatment rate cannot be negative.")
    name = frappe.db.exists("Dental Treatment", treatment_name)
    doc = frappe.get_doc("Dental Treatment", name) if name else frappe.new_doc("Dental Treatment")
    doc.update(dict(treatment_name=treatment_name, category=category, default_rate=default_rate, disabled=disabled))
    if medicines is not None:
        doc.set("medicines", [pick(line, ("item", "dosage", "days")) for line in medicines])
    doc.save()
    return doc.as_dict()


@frappe.whitelist(methods=["POST"])
def add_medicine(item_name: str):
    check()
    item_name = item_name.strip()
    if not item_name:
        frappe.throw("Medicine name is required.")
    return ensure_medicines([item_name])[0]


def medicine_key(name):
    return "".join(name.split()).casefold()


def ensure_medicines(names):
    if not names:
        return []
    # Serialize clinic requests and use a current read even under repeatable-read isolation.
    frappe.db.get_value("Item Group", "Medicine", "name", for_update=True)
    item = frappe.qb.DocType("Item")
    rows = (frappe.qb.from_(item).select(item.name, item.item_name, item.standard_rate)
            .where(item.item_group == "Medicine").for_update().run(as_dict=True))
    existing = {medicine_key(row.item_name): row for row in rows}
    result = []
    for name in names:
        key = medicine_key(name)
        if key not in existing:
            existing[key] = create_medicine(name)
        result.append(existing[key])
    return result


def create_medicine(item_name):
    uom = frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos"
    # The clinic role may create Medicine records through this limited endpoint.
    doc = frappe.get_doc(doctype="Item", item_code=item_name, item_name=item_name,
                         item_group="Medicine", stock_uom=uom, is_stock_item=0)
    doc.insert(ignore_permissions=True)
    return {"name": doc.name, "item_name": doc.item_name, "standard_rate": doc.standard_rate}
