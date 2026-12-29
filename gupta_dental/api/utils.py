import frappe
from gupta_dental.services import consent
from gupta_dental.install import CLINIC_ROLES, ROLE

PATIENT = "Dental Patient"
IDENTITY = ("first_name", "last_name", "phone", "whatsapp_number", "gender", "age", "address", "medical_alert", "blood_group", "allergies")


def check():
    if not set(frappe.get_roles()).intersection({ROLE, "System Manager", *CLINIC_ROLES}):
        frappe.throw("Give this user the role Dental Clinic User", frappe.PermissionError)


def patient_doc(name, permission="read"):
    check()
    frappe.has_permission(PATIENT, permission, doc=name, throw=True)
    doc = frappe.get_doc(PATIENT, name, for_update=permission == "write")
    doc.check_permission(permission)
    return doc


def payload(doc):
    result = doc.as_dict()
    result["consent_form"] = consent.metadata(doc)
    if not result.get("created_by_name"):
        result["created_by_name"] = frappe.db.get_value("User", doc.owner, "full_name") or doc.owner
    return result


def pick(data, fields):
    return {field: data[field] for field in fields if field in data}


def medicine_names(rows):
    codes = {row.item for row in rows if row.item}
    if not codes:
        return {}
    return dict(frappe.get_all("Item", filters={"name": ["in", list(codes)]},
                               fields=["name", "item_name"], as_list=True))
