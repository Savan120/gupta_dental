from base64 import b64decode
from subprocess import check_output
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4

import frappe
from gupta_dental.tests.fixtures import approve_fixture
from frappe.tests import IntegrationTestCase
from PIL import Image

from gupta_dental.api import catalog, patient, payment, visit, whatsapp
from gupta_dental.install import DOCTOR_ROLE


def extract(pdf):
    return " ".join(check_output(["pdftotext", "-", "-"], input=pdf).decode().split())


class TestPrescription(IntegrationTestCase):
    def setUp(self):
        self.addCleanup(frappe.set_user, frappe.session.user)
        frappe.set_user("Administrator")
        self.name = patient.save({"first_name": "Sample", "allergies": "Sample allergy"})["name"]

    def mobile(self, key=None):
        response = patient.download_pdf(self.name, key)
        self.assertEqual(set(response), {"filename", "mime_type", "file_base64"})
        return extract(b64decode(response["file_base64"]))

    def test_blank_and_permissions(self):
        text = self.mobile()
        for value in ("None", "undefined", "null", "Consent", "Morning", "Visit total"):
            self.assertNotIn(value, text)
        with self.assertRaises(frappe.DoesNotExistError):
            patient.download_pdf(self.name, "missing")
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            patient.download_pdf(self.name)

    def test_visit_isolation_and_payment_states(self):
        code = catalog.add_medicine("Sample-" + uuid4().hex)["name"]
        drug = dict(item=code, rate=731, morning="½", evening="2.5 mL", frequency="Weekly",
                    timing="Monday", food="After food", days=5, instructions="Custom schedule")
        first = visit.save(self.name, [dict(treatment="Consultation", rate=100)], [drug],
                           notes="Private notes", clinical={"examination": "Selected exam"})
        key = first["visits"][0]["visit_no"]
        visit.save(self.name, [], [], notes="Other visit")
        self.assertIn("Other visit", self.mobile())
        doc = frappe.get_doc("Dental Patient", self.name)
        data = doc.dental_print_data(key)
        self.assertFalse({"rate", "amount", "price", "discount", "tax"} & data.medicines[0].keys())
        self.assertNotIn("consent_form", data.patient)
        html = frappe.render_template("gupta_dental/templates/patient_summary.html", {"d": data})
        self.assertNotIn("₹731", html)
        self.assertNotIn("consent_form", html)
        receipt = whatsapp.receipt_details(doc, doc.visits[0])
        self.assertNotIn("₹731", whatsapp.receipt_caption(receipt))
        text = extract(whatsapp.render_receipt_pdf(receipt))
        self.assertNotIn("Private notes", text)
        self.assertNotIn("₹731", text)
        for amount, status in [(0, "Unpaid"), (300, "Partly Paid"), (531, "Paid")]:
            if amount:
                payment.collect(self.name, amount, "Cash", visit_no=key)
            text = self.mobile(key)
            for value in (status, "Selected exam", "½", "2.5 mL", "Weekly", "Monday", "₹831", "₹100"):
                self.assertIn(value, text)
            for value in ("Other visit", "₹731", "Consent"):
                self.assertNotIn(value, text)

    def test_old_client_preserves_structured_schedule(self):
        a, b = [catalog.add_medicine("Sample-" + uuid4().hex)["name"] for _ in range(2)]
        first = visit.save(self.name, [], [dict(item=a, morning="½"), dict(item=b, timing="Friday")])
        key = first["visits"][0]["visit_no"]
        updated = visit.save(self.name, [], [dict(item=b), dict(item=a)], visit_no=key)
        self.assertEqual(updated["visit_medicines"][0]["timing"], "Friday")
        self.assertEqual(updated["visit_medicines"][1]["morning"], "½")

    def test_doctor_approval_and_invalidation(self):
        user = frappe.get_doc(doctype="User", first_name="Sample Doctor", email=f"{uuid4().hex}@example.com",
                              send_welcome_email=0, roles=[{"role": DOCTOR_ROLE}]).insert()
        approve_fixture(user)
        result = visit.save(self.name, [dict(treatment="Consultation", aftercare="ડૉક્ટરની સૂચના")],
                            [], consulting_doctor=user.name)
        key = result["visits"][0]["visit_no"]
        doc = frappe.get_doc("Dental Patient", self.name)
        self.assertFalse(doc.dental_print_data().care)
        with self.assertRaises(frappe.PermissionError):
            visit.approve_prescription(self.name, key, str(doc.modified))
        frappe.set_user(user.name)
        visit.approve_prescription(self.name, key, str(doc.modified))
        doc.reload()
        self.assertEqual(doc.dental_print_data().care, [("Consultation", "ડૉક્ટરની સૂચના")])
        self.assertIn("Aftercare", self.mobile())
        doc.visit_treatments[0].aftercare = "Changed"
        doc.save()
        self.assertFalse(doc.dental_print_data().care)

    def test_print_schedule(self):
        from gupta_dental.services.prescription import medicine_data

        def slots(dose, **fields):
            row = frappe._dict(item="Sample", dosage=dose, **fields)
            rx = medicine_data(row, {})
            return rx.morning, rx.afternoon, rx.evening, rx.night

        self.assertEqual(slots("1-0-1"), ("1", "0", "1", ""))
        self.assertEqual(slots("1-0-0"), ("1", "0", "0", ""))
        self.assertEqual(slots("½ - 0 - 2.5"), ("½", "0", "2.5", ""))
        self.assertEqual(slots("1-0-1", night="2"), ("", "", "", "2"))
        for dose in ("Weekly", "1-0-1-0", "1-0-1 after food", "2.5 mL"):
            self.assertEqual(slots(dose), ("", "", "", ""))
        for fields in ({"sos": 1}, {"frequency": "Weekly"}, {"timing": "Monday"}):
            self.assertEqual(slots("1-0-1", **fields), ("", "", "", ""))

    def test_fixed_reverse(self):
        visit.save(self.name, [], [])
        doc = frappe.get_doc("Dental Patient", self.name)
        mobile = b64decode(patient.download_pdf(self.name)["file_base64"])
        sent = whatsapp.render_receipt_pdf(whatsapp.receipt_details(doc, doc.visits[0]))
        desk = frappe.get_print("Dental Patient", doc.name, print_format="Gupta Dental Receipt", as_pdf=True)
        for pdf in (mobile, sent, desk):
            pages = check_output(["pdftotext", "-", "-"], input=pdf).decode().rstrip().split("\f")
            self.assertEqual(len(pages), 2)
            fonts = check_output(["pdffonts", "-f", "2", "-l", "2", "-"], input=pdf).decode()
            self.assertTrue(any("Gujarati" in line and line.split()[-5] == "yes"
                                for line in fonts.splitlines()), fonts)
            for doctor in ("Dr. Ankur Gupta", "Dr. Mrinal Gupta", "Dr. Daksh J. Patel"):
                self.assertIn(doctor, pages[0])
            self.assertIn("Work Done", pages[1])
            self.assertNotIn(self.name, pages[1])
            self.assertNotIn("Sample", pages[1])

    def test_multipage_desk_and_mobile(self):
        doc = frappe.get_doc("Dental Patient", self.name)
        doc.append("visits", {"visit_no": "A", "visit_date": "2026-12-29"})
        for index in range(42):
            doc.append("visit_treatments", dict(visit_no="A", treatment=f"Procedure {index}", qty=1))
            doc.append("visit_medicines", dict(visit_no="A", item=f"Sample {index}", night="½", days=2))
        from gupta_dental.services.prescription import render_pdf

        for renderer, pdf in zip(("mobile", "desk"), (render_pdf(doc.dental_print_data()), frappe.get_print(
            "Dental Patient", doc.name, doc=doc, print_format="Gupta Dental Receipt", as_pdf=True
        ))):
            text = extract(pdf)
            self.assertIn("Procedure 41", text)
            self.assertIn("Sample 41", text)
            self.assertGreater(text.count("Morning"), 1)
            self.assertGreater(text.count("Procedure"), 42)
            reverse = check_output(["pdftotext", "-f", "2", "-l", "2", "-", "-"], input=pdf).decode()
            self.assertIn("Work Done", reverse)
            self.assertNotIn(self.name, reverse)
            self.check_background(pdf, renderer)

    def check_background(self, pdf, renderer):
        with TemporaryDirectory() as directory:
            check_output(["pdftoppm", "-scale-to", "500", "-png", "-", directory + "/page"], input=pdf)
            pages = list(Path(directory).glob("page-*.png"))
            self.assertGreater(len(pages), 1)
            for page in pages:
                if int(page.stem.split("-")[-1]) == 2:
                    continue  # The clinic's fixed writing sheet has no watermark.
                with Image.open(page) as image:
                    gray = image.convert("L")
                    middle = gray.height // 2
                    self.assertLess(self.instrument_columns(gray, 0, middle), 20)
                    # Qt stops painting at the last line on short continuation pages.
                    if renderer == "desk" and int(page.stem.split("-")[-1]) == len(pages):
                        if gray.crop((0, middle, gray.width, gray.height)).getextrema() == (255, 255):
                            continue
                    self.assertGreater(self.instrument_columns(gray, middle, gray.height), 20)

    @staticmethod
    def instrument_columns(gray, start, end):
        bands = 0
        for x in range(10, gray.width - 10):
            pixels = gray.crop((x, start, x + 1, end)).histogram()
            if sum(pixels[235:251]) > gray.height * .20:
                bands += 1
        return bands
