import frappe
from frappe.utils import today

from .utils import patient_doc, payload


@frappe.whitelist(methods=["POST"])
def collect(patient: str, amount: float, mode: str, visit_no: str | None = None,
            reference_no: str | None = None, client_ref: str | None = None, payment_date: str | None = None):
    doc = patient_doc(patient, "write")
    append_payment(doc, amount, mode, visit_no, reference_no, client_ref, payment_date)
    doc.save()
    return payload(doc)


@frappe.whitelist(methods=["POST"])
def delete(patient: str, payment: str):
    doc = patient_doc(patient, "write")
    row = next((row for row in doc.payments if row.name == payment), None)
    if not row:
        frappe.throw("Payment not found.", frappe.DoesNotExistError)
    doc.remove(row)
    doc.save()
    return payload(doc)


def append_payment(doc, amount, mode, visit_no=None, reference_no=None, client_ref=None, payment_date=None):
    if client_ref and any(row.client_ref == client_ref for row in doc.payments):
        return
    doc.append("payments", {
        "amount": amount, "mode": mode, "visit_no": visit_no,
        "reference_no": reference_no, "client_ref": client_ref,
        "payment_date": payment_date or today(), "received_by": frappe.session.user,
    })
