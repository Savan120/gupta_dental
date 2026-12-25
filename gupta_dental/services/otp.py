import hmac
import re
import secrets

import frappe
from frappe.utils.password import get_encryption_key

from .openwa_client import GatewayError, OpenWA, cached_templates

TTL = 300
COOLDOWN = 60
ATTEMPTS = 5
DEFAULT_TEXT = (
    "{{code}} is your Gupta Dental login code.\n\n"
    "Tap to log in: {{link}}\n\nValid for {{minutes}} minutes. Do not share it."
)


def challenge_answer():
    return {
        "challenge": secrets.token_urlsafe(32),
        "expires_in": TTL,
        "resend_after": COOLDOWN,
    }


def limit_requests(scope, identity, maximum, seconds):
    key = f"dental-limit:{scope}:{digest(scope, identity)}"
    with lock(key):
        count = frappe.cache.get_value(key, use_local_cache=False) or 0
        if count >= maximum:
            frappe.throw(
                "Too many requests. Try again later.", frappe.RateLimitExceededError
            )
        remaining = frappe.cache.pttl(frappe.cache.make_key(key))
        # Keep the original Redis window for every increment.
        frappe.cache.set_value(
            key,
            count + 1,
            expires_in_sec=(
                max(1, (remaining + 999) // 1000) if remaining >= 0 else seconds
            ),
        )


def issue_challenge(client, user, number, *, mobile=False):
    answer = challenge_answer()
    challenge = answer["challenge"]
    active = f"dental-otp:active:{user}"
    with lock(active):
        if not mobile:
            limit_requests("password-otp", user, 1, COOLDOWN)
        old = frappe.cache.get_value(active, use_local_cache=False)
        if old:
            frappe.cache.delete_value(challenge_key(old))
            frappe.cache.delete_value(active)
        code = f"{secrets.randbelow(1_000_000):06d}"
        client.send_text(number, login_message(client, code))
        frappe.cache.set_value(
            challenge_key(challenge),
            (user, digest(challenge, code), ATTEMPTS, mobile),
            expires_in_sec=TTL,
        )
        frappe.cache.set_value(active, challenge, expires_in_sec=TTL)
    return answer


def queue_mobile_challenge(user, number):
    answer = challenge_answer()
    challenge = answer["challenge"]
    if user:
        active = f"dental-otp:active:{user}"
        with lock(active):
            if old := frappe.cache.get_value(active, use_local_cache=False):
                frappe.cache.delete_value(challenge_key(old))
            frappe.cache.set_value(active, challenge, expires_in_sec=TTL)
    # Queue dummy requests too, so the HTTP response does not wait on delivery
    # only for numbers that belong to a real user.
    frappe.enqueue(
        "gupta_dental.services.otp.deliver_mobile_challenge",
        queue="short", timeout=60, user_id=user, number=number if user else None, challenge=challenge,
    )
    return answer


def deliver_mobile_challenge(user_id, number, challenge):
    if not user_id:
        return
    active = f"dental-otp:active:{user_id}"
    with lock(active):
        if frappe.cache.get_value(active, use_local_cache=False) != challenge:
            return
        if not frappe.db.get_value("User", user_id, "enabled"):
            return
        try:
            client = OpenWA()
            code = f"{secrets.randbelow(1_000_000):06d}"
            client.send_text("+" + number, login_message(client, code))
        except GatewayError:
            return
        remaining = frappe.cache.pttl(frappe.cache.make_key(active))
        if remaining >= 1000:
            frappe.cache.set_value(challenge_key(challenge), (user_id, digest(challenge, code), ATTEMPTS, True),
                                   expires_in_sec=remaining // 1000)


def consume_challenge(challenge, code):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge) or not re.fullmatch(
        r"[0-9]{6}", code
    ):
        return None
    key = challenge_key(challenge)
    saved = frappe.cache.get_value(key, use_local_cache=False)
    if not saved or len(saved) != 4:
        return None
    active = f"dental-otp:active:{saved[0]}"
    with lock(active):
        saved = frappe.cache.get_value(key, use_local_cache=False)
        if (
            not saved
            or frappe.cache.get_value(active, use_local_cache=False) != challenge
        ):
            return None
        user, expected, attempts, mobile = saved
        if hmac.compare_digest(expected, digest(challenge, code)):
            frappe.cache.delete_value(key)
            frappe.cache.delete_value(active)
            return user, mobile
        remaining = frappe.cache.pttl(frappe.cache.make_key(key))
        if attempts <= 1 or remaining < 1000:
            frappe.cache.delete_value(key)
        else:
            frappe.cache.set_value(
                key,
                (user, expected, attempts - 1, mobile),
                expires_in_sec=remaining // 1000,
            )
    return None


def login_message(client, code):
    row = cached_templates(client).get("login-code", {})
    text = "\n".join(
        row[field] for field in ("header", "body", "footer") if row.get(field)
    )
    if "{{code}}" not in text:
        text = DEFAULT_TEXT
    if "Gupta Dental" not in text:
        text = "Gupta Dental\n" + text
    return (
        text.replace("{{code}}", code)
        .replace("{{minutes}}", "5")
        .replace("{{link}}", f"https://guptadental.duckdns.org/otp#{code}")
    )


def lock(key):
    return frappe.cache.lock(
        frappe.cache.make_key(f"{key}:lock"), timeout=65, blocking_timeout=5
    )


def challenge_key(challenge):
    return f"dental-otp:challenge:{challenge}"


def digest(domain, value):
    key = get_encryption_key().encode()
    return hmac.digest(key, f"gupta-dental:{domain}:{value}".encode(), "sha256").hex()
