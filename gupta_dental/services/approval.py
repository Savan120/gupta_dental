"""Only the assigned doctor can approve a saved visit's patient-facing instructions."""
from collections import defaultdict

import frappe

from gupta_dental.install import DOCTOR_ROLE
from gupta_dental.services.prescription import ASSESSMENT, CARE_FIELDS, RX_FIELDS, VISIT_FIELDS


def snapshots(doc):
    result = defaultdict(list)
    if not doc:
        return result
    identity = ("full_name", "age", "gender", "allergies", "medical_alert", "blood_group")
    fields = (
        ("visits", ("visit_date", "next_visit_date", "consulting_doctor", *VISIT_FIELDS, *(k for k, _ in ASSESSMENT))),
        ("visit_treatments", ("treatment", "tooth_no", "qty", *CARE_FIELDS)),
        ("visit_medicines", ("item", "dosage", "days", "qty", *RX_FIELDS)),
    )
    for table, keys in fields:
        for row in doc.get(table):
            result[row.visit_no].append(tuple(str(row.get(k) or "") for k in keys))
    for key in result:
        result[key].append(tuple(str(doc.get(k) or "") for k in identity))
    return result


def update_approvals(doc, previous):
    approved = {v.visit_no: v.approved_by for v in previous.visits if v.approved_by} if previous else {}
    before, after = (snapshots(previous), snapshots(doc)) if approved else ({}, {})
    for row in doc.visits:
        key = row.visit_no
        row.approved_by = approved.get(key) if before.get(key) == after.get(key) else None
        if key and key == doc.flags.get("approve_dental_visit"):
            if row.consulting_doctor != frappe.session.user or DOCTOR_ROLE not in frappe.get_roles():
                frappe.throw("Only the treating doctor can approve this visit.", frappe.PermissionError)
            row.approved_by = frappe.session.user
