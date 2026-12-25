from collections import defaultdict

import frappe
from frappe.utils import add_days, getdate, today
from gupta_dental.install import REPORT_ROLES

from .utils import PATIENT, check


@frappe.whitelist(methods=["GET", "POST"])
def home():
    check()
    patients = frappe.get_list(
        PATIENT, fields=["total_billed", "total_paid", "total_due", "next_visit_date", "visit_count"],
        limit_page_length=0,
    )
    return {
        "patient_count": len(patients),
        "visit_count": sum(row.visit_count or 0 for row in patients),
        "total_billed": round(sum(row.total_billed or 0 for row in patients), 2),
        "total_paid": round(sum(row.total_paid or 0 for row in patients), 2),
        "total_due": round(sum(row.total_due or 0 for row in patients), 2),
        "followup_count": sum(bool(row.next_visit_date and row.next_visit_date <= getdate()) for row in patients),
    }


@frappe.whitelist(methods=["GET", "POST"])
def cash_flow(from_date: str | None = None, to_date: str | None = None):
    frappe.only_for(REPORT_ROLES)
    end = getdate(to_date or today())
    start = getdate(from_date or add_days(end, -29))
    if start > end:
        frappe.throw("The start date must precede the end date.")
    patients = frappe.get_list(PATIENT, pluck="name", limit_page_length=0)
    payments = frappe.get_all("Dental Patient Payment", filters={
        "parenttype": PATIENT, "parentfield": "payments", "parent": ["in", patients],
        "payment_date": ["between", [start, end]],
    }, fields=["payment_date", "amount", "mode"], order_by="payment_date") if patients else []
    daily = defaultdict(float)
    modes = defaultdict(float)
    for row in payments:
        daily[str(row.payment_date)] += row.amount
        modes[row.mode or "Other"] += row.amount
    return {
        "from_date": start, "to_date": end,
        "total_collected": round(sum(daily.values()), 2),
        "daily": [{"date": date, "amount": round(amount, 2)} for date, amount in daily.items()],
        "by_mode": {mode: round(amount, 2) for mode, amount in modes.items()},
    }
