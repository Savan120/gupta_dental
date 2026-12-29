from math import isfinite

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


@frappe.whitelist(methods=["POST"])
def save_medicine(item: str, standard_rate: float):
    check()
    # The clinic grants catalog editing through Dental Treatment, without broad Item access.
    frappe.has_permission("Dental Treatment", "write", throw=True)
    if not isfinite(standard_rate) or standard_rate < 0:
        frappe.throw("Medicine price must be a finite, nonnegative amount.")

    medicine = frappe.get_doc("Item", item, for_update=True)
    if medicine.item_group != "Medicine" or medicine.disabled:
        frappe.throw("Select an active medicine.")

    rate = flt(standard_rate, medicine.precision("standard_rate"))
    frappe.db.set_value("Item", medicine.name, "standard_rate", rate)
    price = current_selling_price(medicine)
    if price:
        frappe.db.set_value("Item Price", price, "price_list_rate", rate)
    return {"name": medicine.name, "item_name": medicine.item_name, "standard_rate": rate}


def current_selling_price(medicine):
    price_list = medicine.get_selling_price_list()
    if not price_list:
        return None

    # Leave expired, future, customer, batch and bulk prices untouched.
    price = frappe.qb.DocType("Item Price")
    today = frappe.utils.today()
    rows = (
        frappe.qb.from_(price).select(price.name)
        .where((price.item_code == medicine.name) & (price.price_list == price_list) & (price.selling == 1))
        .where((price.uom == medicine.stock_uom) | price.uom.isnull() | (price.uom == ""))
        .where(price.customer.isnull() | (price.customer == ""))
        .where(price.supplier.isnull() | (price.supplier == ""))
        .where(price.batch_no.isnull() | (price.batch_no == ""))
        .where(price.packing_unit.isnull() | (price.packing_unit <= 1))
        .where(price.valid_from.isnull() | (price.valid_from <= today))
        .where(price.valid_upto.isnull() | (price.valid_upto >= today))
        .orderby(price.valid_from, order=frappe.qb.desc)
        .orderby(price.modified, order=frappe.qb.desc)
        .limit(1).for_update()
    ).run()
    return rows[0][0] if rows else None
