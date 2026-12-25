from unittest.mock import Mock, patch
from uuid import uuid4

import frappe
import requests
from frappe.tests import IntegrationTestCase
from frappe.integrations.oauth2 import get_app_wellknown_file

from gupta_dental.api import auth, openwa, whatsapp
from gupta_dental.install import STAFF_ROLE
from gupta_dental.services import otp
from gupta_dental.services.openwa_client import GatewayError, OpenWA
from gupta_dental.services.phone import find_mobile_user, phone_digits


class TestMobileOTP(IntegrationTestCase):
    def setUp(self):
        self.user = "test-" + uuid4().hex
        self.client = Mock()
        self.client.request.return_value = {"status": "ready"}
        self.addCleanup(frappe.cache.delete_value, f"dental-otp:active:{self.user}")

    def issue(self):
        with patch.object(otp, "cached_templates", return_value={}), patch.object(
            otp.secrets, "randbelow", return_value=1234
        ):
            answer = otp.issue_challenge(self.client, self.user, "+919876543210", mobile=True)
        self.addCleanup(frappe.cache.delete_value, otp.challenge_key(answer["challenge"]))
        return answer["challenge"]

    def test_code_with_leading_zero_and_replay(self):
        challenge = self.issue()
        saved = frappe.cache.get_value(otp.challenge_key(challenge))
        self.assertNotIn("001234", saved)
        self.assertEqual(len(saved[1]), 64)
        self.assertIn("/otp#001234", self.client.send_text.call_args.args[1])
        self.assertEqual(otp.consume_challenge(challenge, "001234"), (self.user, True))
        self.assertIsNone(otp.consume_challenge(challenge, "001234"))

    def test_fifth_wrong_code_and_expiry(self):
        challenge = self.issue()
        for _ in range(5):
            self.assertIsNone(otp.consume_challenge(challenge, "123456"))
        self.assertIsNone(otp.consume_challenge(challenge, "001234"))
        challenge = self.issue()
        frappe.cache.expire(frappe.cache.make_key(otp.challenge_key(challenge)), 0)
        self.assertIsNone(otp.consume_challenge(challenge, "001234"))

    def test_new_code_cancels_older_challenge(self):
        first = self.issue()
        second = self.issue()
        self.assertIsNone(otp.consume_challenge(first, "001234"))
        self.assertEqual(otp.consume_challenge(second, "001234"), (self.user, True))

    def test_mobile_lookup_aliases_and_ineligible_users(self):
        for value in ("9876543210", "09876543210", "+91 98765 43210", "919876543210"):
            self.assertEqual(phone_digits(value), "919876543210")
        self.assertEqual(phone_digits("+44 7700 900123"), "447700900123")
        with patch("gupta_dental.services.phone.users_by_phone", return_value=[]):
            self.assertIsNone(find_mobile_user("919876543210"))
        admin = frappe._dict(name="Administrator", mobile_no="09876543210")
        staff = frappe._dict(name="staff@example.com", mobile_no="+91 98765 43210")
        with patch("gupta_dental.services.phone.users_by_phone", return_value=[admin]):
            self.assertIsNone(find_mobile_user("919876543210"))
        with patch("gupta_dental.services.phone.users_by_phone", return_value=[admin, staff]):
            self.assertIsNone(find_mobile_user("919876543210"))
        with patch("gupta_dental.services.phone.users_by_phone", return_value=[staff]), patch.object(
            frappe, "get_roles", return_value=[STAFF_ROLE]
        ):
            self.assertEqual(find_mobile_user("919876543210"), staff.name)

    def test_dummy_response_and_lookup_after_connection_check(self):
        with patch.object(whatsapp, "mobile_otp_enabled", return_value=True), patch.object(
            whatsapp.otp, "limit_requests"
        ) as limits, patch.object(frappe, "enqueue") as enqueue, patch.object(whatsapp, "OpenWA", return_value=self.client), patch.object(
            whatsapp, "find_mobile_user", return_value=None
        ) as lookup:
            answer = whatsapp.request_login_otp("9876543210")
            self.assertEqual(set(answer), {"challenge", "expires_in", "resend_after"})
            self.client.send_text.assert_not_called()
            self.assertIsNone(enqueue.call_args.kwargs["user_id"])
            self.assertIsNone(enqueue.call_args.kwargs["number"])
            self.assertEqual(limits.call_count, 3)
            self.client.request.return_value = {"status": "disconnected"}
            lookup.reset_mock()
            with self.assertRaisesRegex(frappe.ValidationError, "WhatsApp is not connected"):
                whatsapp.request_login_otp("09876543210")
            lookup.assert_not_called()

    def test_password_identity(self):
        manager = Mock()
        manager.user = "staff@example.com"
        manager.force_user_to_reset_password.return_value = False
        with patch.object(auth.LoginManager, "__new__", return_value=manager), patch.object(
            auth, "validate_staff"
        ), patch.object(frappe, "get_system_settings", return_value=False), patch.object(
            auth, "find_mobile_user", return_value=manager.user
        ):
            for value in ("staff@example.com", "9876543210", "09876543210", "+91 98765 43210"):
                self.assertEqual(auth.authenticate_staff(value, "dummy-password"), manager.user)
                manager.authenticate.assert_called_with(manager.user, "dummy-password")

    def test_limit_windows(self):
        for scope, maximum in (("test-number", 1), ("test-hour", 5), ("test-ip", 20)):
            key = f"dental-limit:{scope}:{otp.digest(scope, self.user)}"
            self.addCleanup(frappe.cache.delete_value, key)
            for _ in range(maximum):
                otp.limit_requests(scope, self.user, maximum, 60)
            with self.assertRaises(frappe.RateLimitExceededError):
                otp.limit_requests(scope, self.user, maximum, 60)

    def test_mobile_worker_delivers_without_storing_plaintext(self):
        with patch.object(frappe, "enqueue") as enqueue:
            answer = otp.queue_mobile_challenge(self.user, "919876543210")
        challenge = answer["challenge"]
        self.addCleanup(frappe.cache.delete_value, otp.challenge_key(challenge))
        self.assertNotIn("code", enqueue.call_args.kwargs)
        with patch.object(frappe.db, "get_value", return_value=1), patch.object(
            otp, "OpenWA", return_value=self.client
        ), patch.object(otp, "cached_templates", return_value={}), patch.object(
            otp.secrets, "randbelow", return_value=1234
        ):
            otp.deliver_mobile_challenge(self.user, "919876543210", challenge)
        self.assertEqual(otp.consume_challenge(challenge, "001234"), (self.user, True))

    def test_assetlinks_file(self):
        response = get_app_wellknown_file("/.well-known/assetlinks.json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertIn(b"com.guptadental.clinic", response.get_data())


class TestOpenWAMobile(IntegrationTestCase):
    def test_staff_permissions_and_template_allowlist(self):
        endpoints = [
            (openwa.dashboard, {}), (openwa.session_action, {"action": "start"}),
            (openwa.pairing_code, {"mobile_no": "9876543210"}), (openwa.qr, {}),
            (openwa.list_templates, {}), (openwa.save_template, {"name": "receipt", "body": "Hi"}),
            (openwa.delete_template, {"id": "test"}), (openwa.send_test, {"mobile_no": "9876543210", "text": "Hi"}),
        ]
        current = frappe.session.user
        frappe.set_user("Guest")
        self.addCleanup(frappe.set_user, current)
        with patch.object(frappe, "get_roles", return_value=[STAFF_ROLE]), patch.object(openwa, "OpenWA") as gateway:
            for endpoint, args in endpoints:
                with self.assertRaises(frappe.PermissionError):
                    endpoint(**args)
            gateway.assert_not_called()
            with patch.object(whatsapp, "cached_templates", return_value={
                "receipt": {"id": "public", "body": "Hello"},
                "login-code": {"id": "private", "body": "{{code}}"},
            }):
                self.assertEqual(whatsapp.message_templates(), {
                    "receipt": {"header": None, "body": "Hello", "footer": None}
                })

    def test_gateway_calls_and_error_redaction(self):
        frappe.set_user("Administrator")
        payload = {"id": "sid", "status": "ready", "lastError": "key-must-not-appear"}
        stats = {"messages": {"sent": 2}, "hourlyActivity": [{"hour": 1, "sent": 2}],
                 "topChats": [{"chatId": "919876543210@c.us", "lastActive": "2026-12-25 07:00:00",
                               "text": "must-not-appear"}]}
        client = Mock(session="sid")
        client.request.side_effect = [payload, stats]
        with patch.object(openwa, "OpenWA", return_value=client):
            result = openwa.dashboard()
            self.assertEqual(result["session"]["status"], "ready")
            self.assertEqual(result["hourly"][1]["sent"], 2)
            self.assertEqual(len(result["hourly"]), 24)
            self.assertEqual(result["top_chats"][0]["last_active"], "2026-12-25T07:00:00Z")
            self.assertNotIn("must-not-appear", str(result))
        with patch("gupta_dental.services.openwa_client.get_connection", return_value=(
            "http://127.0.0.1:2785", "sid", "key-must-not-appear"
        )), patch("gupta_dental.services.openwa_client.requests.request",
                 side_effect=requests.Timeout("key-must-not-appear")):
            with self.assertRaisesRegex(GatewayError, "^WhatsApp could not complete the request. Try again.$"):
                OpenWA().request("GET")
