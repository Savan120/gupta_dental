from uuid import uuid4

import frappe
from gupta_dental.tests.fixtures import approve_fixture
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from gupta_dental.api import patient, payment, visit
from gupta_dental.install import DOCTOR_ROLE, OWNER_ROLE, STAFF_ROLE


class TestPatient160(IntegrationTestCase):
    def setUp(self):
        self.original_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, self.original_user)
        self.tag = "Patient160-" + uuid4().hex

    def make_user(self, role):
        return approve_fixture(frappe.get_doc(
            doctype="User", email=f"{uuid4().hex}@example.com", first_name="Patient API Test",
            send_welcome_email=0, roles=[{"role": role}],
        ).insert()).name

    def make_patient(self, suffix=""):
        return patient.save({"first_name": self.tag + suffix})["name"]

    def test_owner_delete_and_staff_denial(self):
        name = self.make_patient()
        for role in (STAFF_ROLE, DOCTOR_ROLE):
            frappe.set_user(self.make_user(role))
            self.assertIs(patient.get(name)["can_delete"], False)
            with self.assertRaises(frappe.PermissionError):
                patient.delete(name)
            frappe.set_user("Administrator")

        frappe.set_user(self.make_user(OWNER_ROLE))
        self.assertIs(patient.get(name)["can_delete"], True)
        self.assertEqual(patient.delete(name), {"deleted": True})
        with self.assertRaises(frappe.DoesNotExistError):
            patient.get(name)
        self.assertEqual(patient.get_list(search=self.tag), [])
        self.assertTrue(frappe.db.exists("Deleted Document", {"deleted_name": name, "deleted_doctype": "Dental Patient"}))

    def test_visit_and_payment_block_deletion(self):
        for add_history in (
            lambda name: visit.save(name, [], []),
            lambda name: payment.collect(name, amount=10, mode="Cash"),
        ):
            name = self.make_patient()
            self.assertIs(patient.get(name)["can_delete"], True)
            add_history(name)
            self.assertIs(patient.get(name)["can_delete"], False)
            with self.assertRaisesRegex(frappe.ValidationError, "cannot be deleted"):
                patient.delete(name)

    def test_link_blocks_deletion_without_leaking_check_messages(self):
        name = self.make_patient()
        frappe.get_doc(
            doctype="Address", address_title=self.tag, address_type="Billing",
            address_line1="Test address", city="Test city", country="India",
            links=[{"link_doctype": "Dental Patient", "link_name": name}],
        ).insert()
        before = list(frappe.message_log)
        self.assertIs(patient.get(name)["can_delete"], False)
        self.assertEqual(frappe.message_log, before)
        with self.assertRaises(frappe.LinkExistsError):
            patient.delete(name)

    def test_followups_use_latest_visit_and_paginate(self):
        due = today()
        earlier = add_days(due, -1)
        future = add_days(due, 1)
        feeds = []
        for index in range(35):
            name = self.make_patient(str(index))
            date = due if index % 2 else earlier
            visit.save(name, [], [], visit_date=earlier, next_visit_date=date)
            feeds.append((date, name))
        blank = self.make_patient("blank")
        visit.save(blank, [], [], visit_date=earlier)
        pages = [patient.get_list(search=self.tag, view="followup", start=start, limit=30) for start in (0, 30)]
        self.assertEqual([len(page) for page in pages], [30, 5])
        expected = sorted(feeds, key=lambda item: item[1])
        expected.sort(key=lambda item: item[0], reverse=True)
        self.assertEqual([row.name for page in pages for row in page], [name for _, name in expected])
        self.assertTrue({
            "name", "full_name", "phone", "whatsapp_number", "total_due", "advance_balance",
            "visit_count", "last_visit_date", "next_visit_date",
        }.issubset(pages[0][0]))

        future_name, blank_name = feeds[0][1], feeds[1][1]
        visit.save(future_name, [], [], visit_date=due, next_visit_date=future)
        visit.save(blank_name, [], [], visit_date=due)
        names = {row.name for row in patient.get_list(search=self.tag, view="followup", limit=100)}
        self.assertEqual(len(names), 33)
        self.assertFalse({future_name, blank_name, blank}.intersection(names))
