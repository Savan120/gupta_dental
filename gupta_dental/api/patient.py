from datetime import date
from base64 import b64encode
from collections import defaultdict

import frappe
from frappe.model.delete_doc import check_if_doc_is_dynamically_linked, check_if_doc_is_linked
from frappe.utils import today

from gupta_dental.services import consent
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
        order_by=order_by, offset=max(0, start), limit=max(1, min(limit, 100)),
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
def download_pdf(name: str, visit_no: str | None = None):
    from gupta_dental.services.prescription import render_pdf

    doc = patient_doc(name)
    pdf = render_pdf(doc.dental_print_data(visit_no))
    return {
        "filename": f"Patient-{doc.name}.pdf",
        "mime_type": "application/pdf",
        "file_base64": b64encode(pdf).decode("ascii"),
    }


def render_patient_pdf(html, embedded_image=None):
    from weasyprint import HTML, URLFetcher
    from weasyprint.urls import URLFetchingError

    from gupta_dental.services.prescription import gujarati_fonts

    allowed = embedded_image if isinstance(embedded_image, tuple) else (embedded_image,)

    allowed += tuple(gujarati_fonts().values())

    def fetch_resource(url):
        if url and url in allowed:
            return URLFetcher().fetch(url)
        raise URLFetchingError("External resources are disabled for patient summaries.")

    from weasyprint.text.fonts import FontConfiguration

    fonts = FontConfiguration()
    front = HTML(string=html, url_fetcher=fetch_resource).render(font_config=fonts)
    reverse_html = frappe.render_template("gupta_dental/templates/dental_reverse.html", {"d": {"fonts": gujarati_fonts()}})
    reverse = HTML(string=reverse_html, url_fetcher=fetch_resource).render(font_config=fonts)
    return front.copy([front.pages[0], *reverse.pages, *front.pages[1:]]).write_pdf()


@frappe.whitelist(methods=["POST"])
def save(data: dict, name: str | None = None):
    check()
    doc = patient_doc(name, "write") if name else frappe.new_doc(PATIENT)
    doc.update(pick(data, (*IDENTITY, "consulting_doctor")))
    doc.save()
    return payload(doc)


@frappe.whitelist(methods=["POST"])
def attach_consent(patient: str, filename: str, file_base64: str):
    frappe.form_dict.pop("file_base64", None)
    doc = patient_doc(patient, "write")
    consent.store(doc, filename, file_base64)
    return get(patient)


@frappe.whitelist(methods=["POST"])
def get_consent(patient: str):
    attachment = consent.current(patient_doc(patient))
    attachment.check_permission("read")
    content = attachment.get_content()
    if isinstance(content, str):
        content = content.encode()
    return {
        "filename": attachment.file_name, "mime_type": consent.file_type(content)[1],
        "file_base64": b64encode(content).decode("ascii"),
    }


@frappe.whitelist(methods=["POST"])
def remove_consent(patient: str):
    doc = patient_doc(patient, "write")
    doc.consent_form = doc.consent_uploaded_on = doc.consent_uploaded_by = None
    doc.save()
    return get(patient)


@frappe.whitelist(methods=["POST"])
def calendar(from_date: str, to_date: str):
    check()
    try:
        start, end = date.fromisoformat(from_date), date.fromisoformat(to_date)
    except ValueError:
        frappe.throw("Use YYYY-MM-DD dates.")
    if not 0 <= (end - start).days < 62:
        frappe.throw("Select a date range of 1 to 62 days.")
    rows = frappe.get_list(
        PATIENT, filters={"next_visit_date": ["between", [start, end]]},
        fields=["name", "full_name", "phone", "whatsapp_number", "gender", "age", "medical_alert",
                "total_due", "visit_count", "last_visit_date", "next_visit_date"],
        order_by="next_visit_date asc, name asc", limit=0,
    )
    if rows:
        add_visit_details(rows)
    return {"rows": rows}


def add_visit_details(rows):
    from frappe.query_builder.functions import Coalesce, NullIf

    patient = frappe.qb.DocType(PATIENT)
    visit = frappe.qb.DocType("Dental Patient Visit")
    line = frappe.qb.DocType("Dental Visit Treatment")
    doctor = frappe.qb.DocType("User")
    by_name = {row.name: row for row in rows}
    latest = {}
    labels = defaultdict(list)
    for row in rows:
        row.update(consulting_doctor_name="", last_notes="", last_treatments="")
    details = (
        frappe.qb.from_(patient)
        .join(visit).on((visit.parent == patient.name) & (visit.visit_date == patient.last_visit_date))
        .left_join(line).on((line.parent == patient.name) & (line.visit_no == visit.visit_no))
        .left_join(doctor).on(doctor.name == Coalesce(NullIf(visit.consulting_doctor, ""), patient.consulting_doctor))
        .select(visit.parent, visit.name, visit.notes, doctor.full_name, line.treatment, line.tooth_no)
        .where(patient.name.isin(list(by_name)))
        .orderby(visit.idx, order=frappe.qb.desc).orderby(line.idx)
    ).run(as_dict=True)
    for detail in details:
        # Match the controller's highest-idx tie break for same-day visits.
        if latest.setdefault(detail.parent, detail.name) != detail.name:
            continue
        row = by_name[detail.parent]
        row.consulting_doctor_name = detail.full_name or ""
        row.last_notes = detail.notes or ""
        if detail.treatment:
            teeth = f" (teeth {detail.tooth_no})" if detail.tooth_no else ""
            labels[row.name].append(detail.treatment + teeth)
    for row in rows:
        row.last_treatments = ", ".join(labels[row.name])


@frappe.whitelist(methods=["POST"])
def treatment_card(name: str):
    import base64

    from gupta_dental.treatment_card.card import make_pdf

    patient = get(name)
    pdf = make_pdf(patient)
    return {"filename": f"{name}-treatment-card.pdf", "file_base64": base64.b64encode(pdf).decode()}
