import frappe

from gupta_dental.api.catalog import ensure_medicines, medicine_key

MEDICINES = (
    "Paracetamol 500 mg",
    "Paracetamol 650 mg",
    "Diclofenac 50 mg + Paracetamol 325 mg",
    "Aceclofenac 100 mg + Serratiopeptidase 15 mg + Paracetamol 325 mg",
    "Aceclofenac 100 mg + Paracetamol 325 mg",
    "Amoxicillin 500 mg",
    "Amoxicillin + Clavulanic acid 625 mg",
    "Metronidazole 400 mg",
    "Cefixime 200 mg",
    "Doxycycline 100 mg",
    "Pantoprazole 40 mg",
    "Rabeprazole 20 mg",
    "Fluconazole 150 mg",
    "Clotrimazole 1% oral preparation",
    "Nystatin oral suspension",
    "Miconazole oral gel",
    "Chlorhexidine 0.2%",
    "Chlorhexidine 0.12%",
    "Povidone iodine gargle",
    "Benzydamine 0.15%",
    "Triamcinolone acetonide 0.1% oral paste",
    "Lignocaine 2% oral gel",
    "Choline salicylate oral gel",
    "Benzocaine 20% gel",
    "Acyclovir 5% cream",
    "Gelatin sponge",
    "Ibuprofen + Paracetamol suspension (5 ml)",
    "Amoxicillin suspension",
    "Amoxicillin + Clavulanate suspension 228.5 mg (5 ml)",
    "Amoxicillin + Clavulanate suspension 375 mg (5 ml)",
    "Metronidazole suspension 200 mg (5 ml)",
)


def ensure_medicine_defaults():
    # ERPNext setup wizard fixtures may not exist yet during app installation.
    uom = frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos"
    if uom == "Nos" and not frappe.db.exists("UOM", uom):
        frappe.get_doc(
            doctype="UOM", uom_name=uom, must_be_whole_number=1, common_code="C62", enabled=1
        ).insert()

    if frappe.db.exists("Item Group", "Medicine"):
        return

    from frappe.utils.nestedset import get_root_of

    root = get_root_of("Item Group")
    if not root:
        root = frappe.get_doc(
            doctype="Item Group", item_group_name=frappe._("All Item Groups"), is_group=1
        ).insert().name
    frappe.get_doc(
        doctype="Item Group", item_group_name="Medicine", parent_item_group=root
    ).insert()


def execute():
    ensure_medicine_defaults()
    existing = {medicine_key(name) for name in frappe.get_all("Item", pluck="item_name") if name}
    ensure_medicines([name for name in MEDICINES if medicine_key(name) not in existing])
