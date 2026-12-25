import frappe


def execute():
    latest = {}
    for visit in frappe.get_all(
        "Dental Patient Visit",
        filters={"parenttype": "Dental Patient", "parentfield": "visits"},
        fields=["parent", "next_visit_date"],
        order_by="parent asc, visit_date desc, idx desc, name desc",
    ):
        latest.setdefault(visit.parent, visit.next_visit_date)

    for patient in frappe.get_all("Dental Patient", fields=["name", "next_visit_date"]):
        next_visit = latest.get(patient.name)
        if patient.next_visit_date != next_visit:
            frappe.db.set_value("Dental Patient", patient.name, "next_visit_date", next_visit, update_modified=False)
