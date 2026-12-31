from unittest.mock import patch
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils.password import has_password

from gupta_dental.api import approval, staff
from gupta_dental.install import CLINIC_ROLES, STAFF_ROLE, OWNER_ROLE
from gupta_dental.www.user_approval import get_context


class TestApprovals(IntegrationTestCase):
    def setUp(self):
        self.addCleanup(frappe.set_user, frappe.session.user)
        frappe.set_user("Administrator")
        self.email = f"{uuid4().hex}@example.com"
        self.queue = self.enterContext(patch("frappe.enqueue"))

    def request_user(self, email, role=STAFF_ROLE):
        return staff.save_user(email, "Example", [role], password="T4!" + uuid4().hex)["approval"]["name"]

    def test_manual(self):
        name = self.request_user(self.email)
        self.assertTrue(has_password(self.email))
        self.assertFalse(frappe.db.get_value("User", self.email, "enabled"))
        self.assertNotIn(STAFF_ROLE, frappe.get_roles(self.email))
        self.assertIn(name, [row.name for row in approval.get_list()["rows"]])
        context = frappe._dict()
        get_context(context)
        self.assertEqual(approval.latest(self.email), "Pending")
        with self.assertRaises(frappe.PermissionError):
            self.request_user(self.email)
        self.assertEqual(approval.decide(name, "reject"), {"status": "rejected"})
        self.assertFalse(has_password(self.email))
        self.assertTrue(approval.decide(name, "approve")["already"])
        second = self.request_user(self.email)
        self.assertIsNone(approval.decide(second, "approve")["setup_link"])
        self.assertIn(STAFF_ROLE, frappe.get_roles(self.email))

    def test_desk(self):
        user = frappe.get_doc(doctype="User", email=self.email, first_name="Desk",
                              mobile_no="+919876543210", send_welcome_email=0,
                              roles=[{"role": STAFF_ROLE}]).insert()
        user.reload()
        self.assertTrue(user.enabled)
        self.assertIsNone(approval.latest(user.name))
        self.assertIn(STAFF_ROLE, frappe.get_roles(user.name))
        self.assertEqual(user.phone, user.mobile_no)
        user.mobile_no = "+919876543211"
        user.save()
        self.assertEqual(user.reload().phone, user.mobile_no)
        user.mobile_no = ""
        user.save()
        self.assertFalse(user.reload().phone)

    def test_mobile_pending_user(self):
        staff.save_user(self.email, "Mobile", [STAFF_ROLE], mobile_no="9876543212",
                        password="T4!" + uuid4().hex)
        user = frappe.get_doc("User", self.email)
        self.assertEqual(user.phone, "+919876543212")
        self.assertEqual(approval.latest(user.name), "Pending")
        user.enabled = 1
        with self.assertRaises(frappe.PermissionError):
            user.save()

    @patch("gupta_dental.api.staff.validate_setup_link")
    def test_roles(self, validate):
        for role in CLINIC_ROLES:
            frappe.set_user("Administrator")
            actor = f"{uuid4().hex}@example.com"
            approval.decide(self.request_user(actor, role), "approve")
            frappe.set_user(actor)
            email = f"{uuid4().hex}@example.com"
            result = staff.save_user(email, "Example", [STAFF_ROLE], setup_link_channel="email")
            name = result["approval"]["name"]
            self.assertFalse(frappe.db.get_value("User", email, "enabled"))
            if role != OWNER_ROLE:
                with self.assertRaises(frappe.PermissionError):
                    approval.get_list()
                with self.assertRaises(frappe.PermissionError):
                    approval.decide(name, "approve")
                with self.assertRaises(frappe.PermissionError):
                    staff.save_user(email, "Example", [OWNER_ROLE], setup_link_channel="email")
                with self.assertRaises(frappe.PermissionError):
                    self.request_user(actor)
                frappe.set_user("Administrator")
            self.queue.reset_mock()
            self.assertEqual(approval.decide(name, "approve")["setup_link"]["status"], "queued")
            self.assertTrue(approval.decide(name, "reject")["already"])
            self.assertEqual(sum(c.args == (approval.deliver_setup_link,) for c in self.queue.call_args_list), 1)

    def test_login_details_and_page(self):
        from gupta_dental.api.auth import issue_token
        from gupta_dental.services.login_details import details

        name = self.request_user(self.email)
        frappe.db.set_value(approval.REQUEST, name, "device", "<b>Redmi</b>")
        context = frappe._dict()
        get_context(context)
        html = frappe.render_template("gupta_dental/www/user-approval.html", context)
        self.assertIn("&lt;b&gt;Redmi&lt;/b&gt;", html)
        self.assertNotIn("<b>Redmi</b>", html)
        self.assertEqual(approval.latest(self.email), "Pending")
        approval.decide(name, "approve")
        with patch("gupta_dental.services.login_details.details", return_value={**details(), "device": "Test"}):
            issue_token(self.email)
        self.assertEqual(staff.get_user(self.email)["last_login_device"], "Test")

    def test_disabled_credentials(self):
        from frappe.auth import validate_api_key_secret
        from frappe.core.doctype.user.user import reset_password
        from frappe.www.login import _generate_temporary_login_link
        from gupta_dental.api import auth, whatsapp

        password = "Test!" + uuid4().hex
        name = staff.save_user(self.email, "Example", [STAFF_ROLE], password=password)["approval"]["name"]
        with patch("frappe.db.commit"), patch("frappe.auth.add_authentication_log"):
            with self.assertRaisesRegex(frappe.AuthenticationError, "waiting for approval"):
                auth.authenticate_staff(self.email, password)
            with self.assertRaises(frappe.AuthenticationError):
                auth.authenticate_staff(self.email, "wrong")
            self.assertNotIn("waiting", frappe.local.response.get("message", ""))
        for status in ("Pending", "Rejected"):
            if status == "Rejected":
                approval.decide(name, "reject")
            with self.assertRaises(frappe.DoesNotExistError):
                _generate_temporary_login_link(self.email, 10)
            with patch("frappe.core.doctype.user.user.User._reset_password") as reset:
                reset_password(self.email)
                reset.assert_not_called()
            with patch.object(whatsapp.otp, "consume_challenge", return_value=(self.email, False)):
                with self.assertRaises((frappe.AuthenticationError, frappe.PermissionError)):
                    whatsapp.verify_otp("challenge", "123456")
            with self.assertRaises(frappe.AuthenticationError):
                validate_api_key_secret("missing-" + self.email, "invalid")
            with self.assertRaises(frappe.AuthenticationError):
                approval.guard_login(frappe._dict(user=self.email))

    def test_existing_and_late_role(self):
        user = frappe.get_doc(doctype="User", email=self.email, first_name="Existing",
                              send_welcome_email=0).insert()
        frappe.db.set_value("User", user.name, "creation", "2020-01-01")
        user.reload().add_roles(STAFF_ROLE)
        self.assertTrue(user.reload().enabled)
        self.assertIsNone(approval.latest(user.name))
        user = frappe.get_doc(doctype="User", email=f"{uuid4().hex}@example.com", first_name="Late",
                              send_welcome_email=0).insert()
        user.add_roles(STAFF_ROLE)
        self.assertTrue(user.reload().enabled)
        self.assertIsNone(approval.latest(user.name))

    def test_device_and_retention(self):
        from gupta_dental.services import login_details

        request = frappe._dict(headers={"X-Gupta-Device": "%3Cb%3E%00%0ARedmi%20" + "A" * 200})
        with patch.object(frappe.local, "request", request, create=True):
            device = login_details.details()["device"]
        self.assertTrue(device.startswith("<b>Redmi "))
        self.assertEqual(len(device), 100)
        name = self.request_user(self.email)
        frappe.db.set_value(approval.REQUEST, name, {"ip_address": "192.0.2.1", "requested_on": "2020-01-01"})
        login_details.expire()
        self.assertFalse(frappe.db.get_value(approval.REQUEST, name, "ip_address"))


class TestTreatmentCard(IntegrationTestCase):
    def test_pdf(self):
        import base64
        from io import BytesIO

        from pypdf import PdfReader, PdfWriter
        from gupta_dental.api import patient

        for count, treatments, pages in [(0, 0, 1), (1, 1, 1), (1, 8, 1), (14, 1, 2)]:
            data = dict(name="GDC-TEST", full_name="Test Patient",
                        visits=[dict(visit_no=i, visit_date=f"2026-12-{i+1:02}", net_amount=123456.5)
                                for i in range(count)],
                        visit_treatments=[dict(visit_no=i, treatment="Treatment", tooth_no="13, 14, 23, 34")
                                          for i in range(count) for _ in range(treatments)])
            with patch.object(patient, "get", return_value=data) as get:
                result = patient.treatment_card(data["name"])
                get.assert_called_once_with(data["name"])
            self.assertEqual(result["filename"], "GDC-TEST-treatment-card.pdf")
            pdf = PdfReader(BytesIO(base64.b64decode(result["file_base64"])))
            self.assertEqual(len(pdf.pages), pages)
            self.assertEqual(len(pdf.get_fields()), 18 * pages)
            text = [page.extract_text() for page in pdf.pages]
            self.assertEqual("".join(text).count("Treatment"), count * treatments)
            self.assertNotIn("Sample Patient", "".join(text))
            if pages == 2:
                self.assertNotIn("12-12-2026", text[0])
                self.assertIn("12-12-2026", text[1])
            writer = PdfWriter(clone_from=pdf)
            writer.update_page_form_field_values(writer.pages[0], {"Advice 1.1": "/Yes"}, auto_regenerate=False)
            self.assertEqual(writer.pages[0]["/Annots"][0].get_object()["/AS"], "/Yes")

    def test_permission(self):
        from gupta_dental.api import patient

        self.addCleanup(frappe.set_user, frappe.session.user)
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            patient.treatment_card("GDC-TEST")
