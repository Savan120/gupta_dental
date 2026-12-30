from uuid import uuid4

import frappe
from gupta_dental.tests.fixtures import approve_fixture
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from gupta_dental.api import catalog, patient, visit, whatsapp
from gupta_dental.install import CLINIC_ROLES, ROLE


class TestMedicinePricing(IntegrationTestCase):
    def setUp(self):
        self.addCleanup(frappe.set_user, frappe.session.user)
        frappe.set_user("Administrator")
        self.code = catalog.add_medicine("Medicine-" + uuid4().hex)["name"]
        self.item = frappe.get_doc("Item", self.code)

    def test_clinic_roles_and_selling_price(self):
        def price(start):
            return frappe.get_doc(
                doctype="Item Price", item_code=self.code, price_list=self.item.get_selling_price_list(),
                uom=self.item.stock_uom, price_list_rate=50, valid_from=start,
            ).insert()

        current = price(today())
        future = price(add_days(today(), 1))
        for index, role in enumerate((*CLINIC_ROLES, ROLE)):
            user = frappe.get_doc(doctype="User", first_name="Pricing", email=f"{uuid4().hex}@example.com",
                                  send_welcome_email=0, roles=[{"role": role}]).insert()
            approve_fixture(user)
            frappe.set_user(user.name)
            rate = 120.25 + index
            result = catalog.save_medicine(self.code, rate)
            self.assertEqual(result, {"name": self.code, "item_name": self.item.item_name, "standard_rate": rate})
            self.assertIn(result, catalog.get_catalog()["medicines"])
            frappe.set_user("Administrator")
            self.assertEqual(current.reload().price_list_rate, rate)
        catalog.save_medicine(self.code, 0)
        self.assertEqual(current.reload().price_list_rate, 0)
        self.assertEqual(self.item.reload().standard_rate, 0)
        self.assertEqual(future.reload().price_list_rate, 50)

    def test_invalid_updates(self):
        with self.assertRaises(frappe.ValidationError):
            catalog.save_medicine(self.code, -1)
        frappe.db.set_value("Item", self.code, "disabled", 1)
        with self.assertRaises(frappe.ValidationError):
            catalog.save_medicine(self.code, 1)
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            catalog.save_medicine(self.code, 1)

    def test_visit_keeps_explicit_prices(self):
        catalog.save_medicine(self.code, 120)
        self.assertFalse(frappe.db.exists("Item Price", {"item_code": self.code}))
        name = patient.save({"first_name": uuid4().hex})["name"]
        line = dict(item=self.code, qty=2, dosage="1-0-1", days=3)
        visit.save(name, [], [dict(line, rate=0), dict(line, rate=100)])
        catalog.save_medicine(self.code, 250)
        doc = frappe.get_doc("Dental Patient", name)
        self.assertEqual(doc.total_billed, 200)
        self.assertEqual([row.rate for row in doc.visit_medicines], [0, 100])
        receipt = whatsapp.receipt_details(doc, doc.visits[0])
        self.assertEqual([amount for _, amount in receipt["items"]], ["", ""])
