from base64 import b64encode
from collections import defaultdict

import frappe
from frappe.model.delete_doc import check_if_doc_is_dynamically_linked, check_if_doc_is_linked
from frappe.utils import today

from .utils import IDENTITY, PATIENT, check, patient_doc, payload, pick


@frappe.whitelist(methods=["GET", "POST"])
def get_list(search: str = "", view: str = "all", start: int = 0, limit: int = 20):
    check()
    filters = {}
    order_by = "modified desc, name desc"
    if view == "due":
        filters["total_due"] = [">", 0]
    elif view == "followup":
        filters = [["next_visit_date", "<=", today()], ["next_visit_date", "is", "set"]]
        order_by = "next_visit_date desc, name asc"
    elif view != "all":
        frappe.throw("Invalid patient view.")
    return frappe.get_list(
        PATIENT, filters=filters,
        or_filters={field: ["like", f"%{search}%"] for field in ("full_name", "phone", "name")} if search else None,
        fields=["name", *IDENTITY, "consulting_doctor", "full_name", "owner", "created_by_name",
                "total_billed", "total_paid", "total_due",
                "advance_balance", "visit_count", "last_visit_date", "next_visit_date"],
        order_by=order_by, start=max(0, start), page_length=max(1, min(limit, 100)),
    )


@frappe.whitelist(methods=["GET", "POST"])
def get(name: str):
    doc = patient_doc(name)
    return {
        **payload(doc),
        "can_delete": bool(doc.has_permission("delete") and not doc.has_patient_history() and not is_linked(doc)),
    }


@frappe.whitelist(methods=["POST"])
def delete(name: str):
    check()
    doc = frappe.get_doc(PATIENT, name, for_update=True)
    doc.check_permission("delete")
    doc.check_patient_history()
    if is_linked(doc):
        frappe.throw("This patient is linked to another document and cannot be deleted.", frappe.LinkExistsError)
    frappe.delete_doc(PATIENT, name)
    return {"deleted": True}


def is_linked(doc):
    message_count = len(frappe.message_log)
    try:
        check_if_doc_is_linked(doc)
        check_if_doc_is_dynamically_linked(doc)
    except frappe.LinkExistsError:
        return True
    finally:
        del frappe.message_log[message_count:]
    return False


@frappe.whitelist(methods=["POST"])
def download_pdf(name: str):
    doc = patient_doc(name)
    patient = payload(doc)
    clinic = frappe.db.get_singles_dict("Dental Clinic Settings")
    doctors = {doc.consulting_doctor, *(row.consulting_doctor for row in doc.visits)} - {None, ""}
    doctor_names = dict(frappe.get_all("User", filters={"name": ["in", sorted(doctors)]},
                                      fields=["name", "full_name"], as_list=True)) if doctors else {}
    treatments, medicines = defaultdict(list), defaultdict(list)
    for row in doc.visit_treatments:
        treatments[row.visit_no].append(row)
    for row in doc.visit_medicines:
        medicines[row.visit_no].append(row)
    html = frappe.render_template("gupta_dental/templates/patient_summary.html", {
        "patient": patient, "clinic": clinic, "doctor_names": doctor_names,
        "treatments": treatments, "medicines": medicines,
    })
    pdf = render_patient_pdf(html)
    return {
        "filename": f"Patient-{doc.name}.pdf",
        "mime_type": "application/pdf",
        "file_base64": b64encode(pdf).decode("ascii"),
    }


def render_patient_pdf(html, embedded_image=None):
    from weasyprint import HTML, URLFetcher
    from weasyprint.urls import URLFetchingError

    def fetch_resource(url):
        if embedded_image and url == embedded_image:
            return URLFetcher().fetch(url)
        raise URLFetchingError("External resources are disabled for patient summaries.")

    return HTML(string=html, url_fetcher=fetch_resource).write_pdf()


@frappe.whitelist(methods=["POST"])
def save(data: dict, name: str | None = None):
    check()
    doc = patient_doc(name, "write") if name else frappe.new_doc(PATIENT)
    doc.update(pick(data, (*IDENTITY, "consulting_doctor")))
    doc.save()
    return payload(doc)
