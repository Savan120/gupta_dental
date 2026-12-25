import frappe
from frappe.utils import add_days, flt, getdate, today

from gupta_dental.install import DOCTOR_ROLE, REPORT_ROLES

from .staff import clinic_users
from .utils import PATIENT, check


@frappe.whitelist(methods=["GET", "POST"])
def list_doctors():
    check()
    return doctor_names(clinic_users({DOCTOR_ROLE}), active_only=True)


@frappe.whitelist(methods=["GET", "POST"])
def report(from_date: str | None = None, to_date: str | None = None, doctor: str | None = None):
    frappe.only_for(REPORT_ROLES)
    end = getdate(to_date or today())
    start = getdate(from_date or add_days(end, -29))
    if start > end:
        frappe.throw("The start date must precede the end date.")

    patients = {
        row.name: row.full_name
        for row in frappe.get_list(PATIENT, fields=["name", "full_name"], page_length=0)
    }
    filters = {
        "parenttype": PATIENT, "parentfield": "visits",
        "parent": ["in", list(patients)],
        "visit_date": ["between", [start, end]],
    }
    if doctor:
        filters["consulting_doctor"] = ["is", "not set"] if doctor == "__unassigned__" else doctor
    visits = frappe.get_all(
        "Dental Patient Visit", filters=filters,
        fields=["parent", "visit_no", "visit_date", "consulting_doctor", "net_amount", "paid_amount", "balance"],
        order_by="visit_date desc, name desc",
    ) if patients else []
    names = {row.name: row.full_name for row in doctor_names({v.consulting_doctor for v in visits} - {None, ""})}
    groups = {}
    for visit in visits:
        key = visit.consulting_doctor or ""
        visit.patient_name = patients[visit.parent]
        visit.doctor_name = names.get(key, key) if key else "Unassigned"
        group = groups.setdefault(key, {
            "doctor": key or None, "doctor_name": visit.doctor_name, "patients": set(),
            "visit_count": 0, "billed": 0, "collected": 0, "due": 0,
        })
        group["patients"].add(visit.parent)
        group["visit_count"] += 1
        group["billed"] += flt(visit.net_amount)
        group["collected"] += flt(visit.paid_amount)
        group["due"] += flt(visit.balance)
    summary = []
    for group in groups.values():
        group["patient_count"] = len(group.pop("patients"))
        for field in ("billed", "collected", "due"):
            group[field] = flt(group[field], 2)
        summary.append(group)
    summary.sort(key=lambda row: row["doctor_name"].casefold())
    return {"from_date": start, "to_date": end, "summary": summary, "visits": visits}


def doctor_names(users, active_only=False):
    if not users:
        return []
    filters = {"name": ["in", sorted(users)]}
    if active_only:
        filters["enabled"] = 1
    return frappe.get_all("User", filters=filters, fields=["name", "full_name"], order_by="full_name asc, name asc")
