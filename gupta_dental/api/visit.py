from collections import defaultdict, deque
from uuid import uuid4

import frappe
from frappe.utils import today

from gupta_dental.services.prescription import CARE_FIELDS, RX_FIELDS, VISIT_FIELDS

from .payment import append_payment
from .utils import patient_doc, payload, pick


@frappe.whitelist(methods=["POST"])
def save(patient: str, treatments: list, medicines: list, visit_no: str | None = None,
         visit_date: str | None = None, next_visit_date: str | None = None,
         chief_complaint: str | None = None, diagnosis: str | None = None,
         notes: str | None = None, discount: float = 0, payment: dict | None = None,
         consulting_doctor: str | None = None, clinical: dict | None = None):
    doc = patient_doc(patient, "write")
    if not visit_no and payment and payment.get("client_ref"):
        if any(row.client_ref == payment["client_ref"] for row in doc.payments):
            return payload(doc)
    row = find_visit(doc, visit_no) if visit_no else doc.append("visits", {"visit_no": uuid4().hex})
    if consulting_doctor is not None:
        row.consulting_doctor = consulting_doctor
    elif not visit_no:
        row.consulting_doctor = doc.consulting_doctor
    row.update({
        "visit_date": visit_date or row.visit_date or today(), "next_visit_date": next_visit_date,
        "chief_complaint": chief_complaint, "diagnosis": diagnosis, "notes": notes, "discount": discount,
    })
    row.update(pick(clinical or {}, VISIT_FIELDS))
    tables = (
        ("visit_treatments", treatments, ("treatment", "tooth_no", "qty", "rate")),
        ("visit_medicines", medicines, ("item", "dosage", "days", "qty", "rate")),
    )
    validate_medicines(medicines)
    for table, lines, fields in tables:
        replace_lines(doc, table, row.visit_no, lines, fields)
    if payment:
        append_payment(doc, visit_no=row.visit_no, **pick(
            payment, ("amount", "mode", "reference_no", "client_ref", "payment_date")
        ))
    doc.save()
    return payload(doc)


@frappe.whitelist(methods=["POST"])
def delete(patient: str, visit_no: str):
    doc = patient_doc(patient, "write")
    row = find_visit(doc, visit_no)
    if row.paid_amount or any(p.visit_no == visit_no for p in doc.payments):
        frappe.throw("A visit with payments cannot be deleted.")
    doc.remove(row)
    for table in ("visit_treatments", "visit_medicines"):
        clear_lines(doc, table, visit_no)
    doc.save()
    return payload(doc)


def validate_medicines(lines):
    codes = {line.get("item") for line in lines}
    if not codes:
        return
    active = frappe.get_all("Item", filters={
        "name": ["in", list(codes)], "item_group": "Medicine", "disabled": 0,
    }, pluck="name")
    if codes != set(active):
        frappe.throw("Select an active medicine.")


def replace_lines(doc, table, key, lines, fields):
    # Older clients omit the new fields. Match unchanged prescriptions even after a reorder.
    extra = RX_FIELDS if table == "visit_medicines" else CARE_FIELDS

    def identity(row):
        return tuple(str(row.get(k) or "") for k in fields if k not in ("qty", "rate"))

    previous = defaultdict(deque)
    for row in doc.get(table):
        if row.visit_no == key:
            previous[identity(row)].append(pick(row.as_dict(), extra))
    clear_lines(doc, table, key)
    for line in lines:
        matches = previous[identity(line)]
        preserved = matches.popleft() if matches else {}
        doc.append(table, {"qty": 1, **preserved, **pick(line, fields + extra), "visit_no": key})


def clear_lines(doc, table, visit_no):
    for row in list(doc.get(table)):
        if row.visit_no == visit_no:
            doc.remove(row)


def find_visit(doc, visit_no):
    for row in doc.visits:
        if row.visit_no == visit_no:
            return row
    frappe.throw("Visit not found.", frappe.DoesNotExistError)


@frappe.whitelist(methods=["POST"])
def approve_prescription(patient: str, visit_no: str, modified: str):
    doc = patient_doc(patient, "write")
    find_visit(doc, visit_no)
    if str(doc.modified) != modified:
        frappe.throw("Reload and review this visit before approval.", frappe.TimestampMismatchError)
    doc.flags.approve_dental_visit = visit_no
    doc.save()
    return {"visit_no": visit_no, "modified": doc.modified}
