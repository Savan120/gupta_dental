import frappe
from frappe.model.document import Document
from frappe.utils import flt, getdate
from gupta_dental.install import DOCTOR_ROLE


def visit_order(row):
    return getdate(row.visit_date), row.idx


class DentalPatient(Document):
    def dental_print_data(self, visit_no=None):
        from gupta_dental.api.visit import find_visit
        from gupta_dental.services.prescription import prescription

        self.check_permission("read")
        visit = find_visit(self, visit_no) if visit_no else max(self.visits, key=visit_order, default=None)
        return prescription(self, visit)

    def validate_approvals(self):
        from gupta_dental.services.approval import update_approvals

        update_approvals(self, self.get_doc_before_save())

    def before_validate(self):
        previous = self.get_doc_before_save()
        if previous and previous.created_by_name:
            self.created_by_name = previous.created_by_name
        else:
            creator = previous.owner if previous else frappe.session.user
            self.created_by_name = frappe.db.get_value("User", creator, "full_name") or creator

    def validate(self):
        self.validate_consulting_doctors()
        self.full_name = " ".join(filter(None, (self.first_name, self.last_name)))
        self.validate_approvals()
        visits = {row.visit_no: row for row in self.visits}
        if len(visits) != len(self.visits):
            frappe.throw("Visit numbers must be unique.")
        for visit in self.visits:
            visit.net_amount = 0
            if flt(visit.discount) < 0:
                frappe.throw("Discount cannot be negative.")
        for row in (*self.visit_treatments, *self.visit_medicines):
            if row.visit_no not in visits or flt(row.qty) <= 0 or flt(row.rate) < 0:
                frappe.throw("Each bill line needs a valid visit, positive quantity and nonnegative rate.")
            row.amount = flt(row.qty * flt(row.rate), 2)
            visits[row.visit_no].net_amount += row.amount
        for visit in self.visits:
            visit.net_amount = max(0, flt(visit.net_amount - flt(visit.discount), 2))
            visit.balance = visit.net_amount
            visit.paid_amount = 0

        self.allocate_payments(visits)
        self.visit_count = len(visits)
        latest = max(self.visits, key=visit_order, default=None)
        self.last_visit_date = latest.visit_date if latest else None
        self.next_visit_date = latest.next_visit_date if latest else None

    def has_patient_history(self):
        return bool(self.consent_form or self.visits or self.payments or self.visit_treatments or self.visit_medicines)

    def check_patient_history(self):
        if self.has_patient_history():
            frappe.throw("This patient has a consent form, visits, payments, treatments, or medicines and cannot be deleted.")

    def on_trash(self):
        self.check_patient_history()

    def validate_consulting_doctors(self):
        previous = self.get_doc_before_save()
        old_doctor = previous.consulting_doctor if previous else None
        old_visits = {row.name: row.consulting_doctor for row in previous.visits} if previous else {}
        changed = {self.consulting_doctor} if self.consulting_doctor != old_doctor else set()
        for visit in self.visits:
            if visit.consulting_doctor != old_visits.get(visit.name):
                changed.add(visit.consulting_doctor)
        changed.difference_update({None, ""})
        if not changed:
            return
        doctors = set(frappe.get_all("Has Role", filters={
            "parenttype": "User", "parentfield": "roles", "role": DOCTOR_ROLE,
            "parent": ["in", sorted(changed)],
        }, pluck="parent"))
        active = set(frappe.get_all("User", filters={"name": ["in", sorted(doctors)], "enabled": 1},
                                    pluck="name")) if doctors else set()
        if changed - active:
            frappe.throw("Select an active Dental Clinic Doctor.")

    def allocate_payments(self, visits):
        ordered = sorted(self.visits, key=visit_order)
        self.advance_balance = self.total_paid = 0
        refs = set()
        for payment in self.payments:
            if flt(payment.amount) <= 0 or (payment.visit_no and payment.visit_no not in visits):
                frappe.throw("Payment needs a positive amount and a valid visit if specified.")
            if payment.client_ref:
                if payment.client_ref in refs:
                    frappe.throw("Payment reference already exists.")
                refs.add(payment.client_ref)
            remaining = flt(payment.amount, 2)
            self.total_paid += remaining
            preferred = visits.get(payment.visit_no)
            targets = [preferred, *(v for v in ordered if v != preferred)] if preferred else ordered
            for visit in targets:
                amount = min(remaining, visit.balance)
                visit.balance = flt(visit.balance - amount, 2)
                visit.paid_amount = flt(visit.paid_amount + amount, 2)
                remaining = flt(remaining - amount, 2)
                if not remaining:
                    break
            self.advance_balance += remaining
        for visit in ordered:
            visit.payment_status = (
                "Paid" if not visit.balance else "Partly Paid" if visit.paid_amount else "Unpaid"
            )
        self.total_billed = flt(sum(v.net_amount for v in ordered), 2)
        self.total_due = flt(sum(v.balance for v in ordered), 2)
        self.total_paid = flt(self.total_paid, 2)
        self.advance_balance = flt(self.advance_balance, 2)
