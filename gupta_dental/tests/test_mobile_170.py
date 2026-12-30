from base64 import b64decode, b64encode
from io import BytesIO
from subprocess import check_output
from uuid import uuid4

import frappe
from gupta_dental.tests.fixtures import approve_fixture
from frappe.tests import IntegrationTestCase
from PIL import Image
from frappe.utils.response import download_private_file
from werkzeug.exceptions import Forbidden

from gupta_dental.api import catalog, patient, visit, whatsapp
from gupta_dental.patches import standard_medicines


class TestMobile170(IntegrationTestCase):
    def setUp(self):
        self.addCleanup(frappe.set_user, frappe.session.user)
        frappe.set_user("Administrator")
        self.tag = uuid4().hex
        self.name = patient.save({"first_name": self.tag})["name"]

    def test_calendar(self):
        other = patient.save({"first_name": self.tag})["name"]
        names = {self.name, other}
        for name in names:
            visit.save(name, [{"treatment": "Consultation", "tooth_no": "36, 37", "rate": 100}], [],
                       visit_date="2026-12-29", next_visit_date="2027-01-28", notes="Review")

        def matches(start="2027-01-01", end="2027-01-31"):
            return [r for r in patient.calendar(start, end)["rows"] if r.name in names]

        self.assertFalse(matches("2026-12-01", "2026-12-31"))
        rows = matches()
        self.assertEqual([r.name for r in rows], sorted(names))
        self.assertEqual(rows[0].last_treatments, "Consultation (teeth 36, 37)")
        self.assertEqual(rows[0].last_notes, "Review")
        visit.save(other, [], [], visit_date="2026-12-29")
        self.assertEqual([r.name for r in matches()], [self.name])
        with self.assertRaises(frappe.ValidationError):
            matches(end="2027-03-04")

    def test_consent(self):
        self.assertIsNone(patient.get(self.name)["consent_form"])
        staff = frappe.get_doc(doctype="User", first_name="Clinic", email=f"{self.tag}@example.com",
                               send_welcome_email=0, roles=[{"role": "Dental Clinic Staff"}]).insert()
        approve_fixture(staff)
        frappe.set_user(staff.name)
        for fmt in ("PDF", "JPEG", "PNG"):
            buf = BytesIO()
            exif = Image.Exif()
            exif[270] = self.tag
            Image.new("RGB", (3, 3)).save(buf, fmt, **({"exif": exif} if fmt == "JPEG" else {}))
            data = b64encode(buf.getvalue()).decode()
            result = patient.attach_consent(self.name, "../test.exe", data)
            self.assertFalse(result["can_delete"])
            self.assertNotIn("/private/", str(result))
            self.assertEqual(patient.get_consent(self.name)["file_base64"], data)
            frappe.set_user("Administrator")
            with self.assertRaises(frappe.ValidationError):
                patient.delete(self.name)
            frappe.set_user(staff.name)
        for data in (b"MZfake", b"%PDF-" + bytes(6 * 1024 * 1024)):
            with self.assertRaises(frappe.ValidationError):
                patient.attach_consent(self.name, "fake.pdf", b64encode(data).decode())
        files = frappe.get_all("File", filters={"attached_to_name": self.name, "is_private": 1}, pluck="name")
        self.assertEqual(len(files), 3)
        frappe.set_user("Guest")
        self.assertFalse(frappe.get_doc("File", files[0]).has_permission("read"))
        with self.assertRaises(Forbidden):
            download_private_file(frappe.get_doc("File", files[0]).file_url)
        with self.assertRaises(frappe.PermissionError):
            patient.calendar("2027-01-01", "2027-01-31")
        for method in (patient.get_consent, patient.remove_consent):
            with self.assertRaises(frappe.PermissionError):
                method(self.name)
        with self.assertRaises(frappe.PermissionError):
            patient.attach_consent(self.name, "file.pdf", "abc")
        frappe.set_user("Administrator")
        self.assertIsNone(patient.remove_consent(self.name)["consent_form"])
        self.assertTrue(all(frappe.db.exists("File", name) for name in files))

    def test_catalog_and_receipt(self):
        count = frappe.db.count("Item")
        standard_medicines.execute()
        standard_medicines.execute()
        code = catalog.add_medicine("PARACETAMOL 650mg")["name"]
        self.assertEqual(count, frappe.db.count("Item"))
        line = dict(item=code, dosage="1-0-1", days=3)
        catalog.save_treatment(self.tag, medicines=[line])
        catalog.save_treatment(self.tag, default_rate=500)

        def defaults():
            return next(t.medicines for t in catalog.get_catalog()["treatments"] if t.name == self.tag)

        self.assertEqual(defaults(), [dict(line, item_name=frappe.db.get_value("Item", code, "item_name"))])
        with self.assertRaises(frappe.ValidationError):
            catalog.save_treatment(self.tag, medicines=[{"item": self.tag}])
        catalog.save_treatment(self.tag, medicines=[])
        self.assertEqual(defaults(), [])
        frappe.db.set_value("Item", code, "standard_rate", 250)
        teeth = "11-18, 21-28, 31-38, 41-48"
        result = visit.save(self.name, [dict(treatment=self.tag, tooth_no=teeth, qty=2, rate=500)],
                            [dict(line, rate=0)])
        self.assertEqual(result["total_billed"], 1000)
        doc = frappe.get_doc("Dental Patient", self.name)
        self.assertEqual(doc.visit_treatments[0].tooth_no, teeth)
        receipt = whatsapp.receipt_details(doc, doc.visits[0])
        self.assertEqual(receipt["items"][-1][1], "")
        for pdf in (b64decode(patient.download_pdf(self.name)["file_base64"]), whatsapp.render_receipt_pdf(receipt)):
            text = " ".join(check_output(["pdftotext", "-", "-"], input=pdf).decode().split())
            self.assertIn(teeth, text)
            self.assertIn("1-0-1", text)
            self.assertIn("3 days", text)
