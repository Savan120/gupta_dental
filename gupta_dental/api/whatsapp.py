from base64 import b64encode
from pathlib import Path

import frappe
from frappe.utils import cint, flt, fmt_money, formatdate

from gupta_dental.gupta_dental.doctype.dental_openwa_settings.dental_openwa_settings import SETTINGS
from gupta_dental.services import otp
from gupta_dental.services.openwa_client import GatewayError, OpenWA, cached_templates
from gupta_dental.services.phone import find_mobile_user, phone_digits

from .auth import authenticate_staff, issue_token, validate_staff
from .patient import render_patient_pdf
from .utils import check, medicine_names, patient_doc
from .visit import find_visit

CLINIC_TEMPLATES = ("receipt", "payment-reminder", "appointment-reminder")


@frappe.whitelist(methods=["POST"])
def get_settings():
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    doc.check_permission("read")
    return settings_payload(doc)


@frappe.whitelist(methods=["POST"])
def save_settings(gateway_url: str, session_id: str, require_whatsapp_otp: bool, api_key: str | None = None,
                  allow_mobile_otp_login: bool | None = None):
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    doc.check_permission("write")
    doc.gateway_url = gateway_url
    doc.session_id = session_id
    doc.require_whatsapp_otp = int(require_whatsapp_otp)
    if allow_mobile_otp_login is not None:
        doc.allow_mobile_otp_login = int(allow_mobile_otp_login)
    if api_key and api_key.strip():
        doc.api_key = api_key.strip()
    doc.save()
    return settings_payload(doc)


def settings_payload(doc):
    url, session, key = doc.connection()
    return {
        "gateway_url": url or "",
        "session_id": session or "",
        "require_whatsapp_otp": bool(doc.require_whatsapp_otp),
        "allow_mobile_otp_login": bool(doc.allow_mobile_otp_login),
        "has_api_key": bool(key),
        "configured": bool(url and session and key),
    }


@frappe.whitelist(allow_guest=True, methods=["POST"])
def request_otp(usr: str, pwd: str):
    user = authenticate_staff(usr, pwd)
    number = frappe.db.get_value("User", user, "mobile_no")
    if not number:
        frappe.throw("Ask your administrator to set your WhatsApp number.")
    try:
        return otp.issue_challenge(OpenWA(), user, number)
    except GatewayError as exc:
        frappe.throw(str(exc))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def request_login_otp(mobile_no: str):
    if not mobile_otp_enabled():
        frappe.throw("Mobile OTP login is turned off. Use your password.")
    number = phone_digits(mobile_no)
    identity = number or "invalid"
    otp.limit_requests("mobile-ip", frappe.local.request_ip or "unknown", 20, 3600)
    otp.limit_requests("mobile-number-minute", identity, 1, 60)
    otp.limit_requests("mobile-number-hour", identity, 5, 3600)
    try:
        client = OpenWA()
        if client.request("GET").get("status") != "ready":
            raise GatewayError
    except GatewayError:
        frappe.throw("WhatsApp is not connected. Use your password.")
    user = find_mobile_user(number, log_duplicates=True)
    if user:
        try:
            validate_staff(user, check_hours=True)
        except (frappe.AuthenticationError, frappe.PermissionError):
            user = None
    return otp.queue_mobile_challenge(user, number)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def verify_otp(challenge: str, code: str):
    match = otp.consume_challenge(challenge, code)
    if not match or (match[1] and not mobile_otp_enabled()):
        frappe.throw("Invalid or expired code.", frappe.AuthenticationError)
    validate_staff(match[0], check_hours=True)
    return issue_token(match[0])


@frappe.whitelist(methods=["POST"])
def message_templates():
    check()
    rows = cached_templates()
    return {name: {field: rows[name].get(field) for field in ("header", "body", "footer")}
            for name in CLINIC_TEMPLATES if name in rows}


def mobile_otp_enabled():
    return bool(cint(frappe.db.get_single_value(SETTINGS, "allow_mobile_otp_login")))


@frappe.whitelist(methods=["POST"])
def send_patient_message(patient: str, text: str):
    doc = patient_doc(patient)
    number = doc.whatsapp_number or doc.phone
    if not number:
        frappe.throw("This patient has no WhatsApp number.")
    return send_text(number, text)


@frappe.whitelist(methods=["POST"])
def send_receipt(patient: str, visit_no: str):
    doc = patient_doc(patient)
    visit = find_visit(doc, visit_no)
    number = doc.whatsapp_number or doc.phone
    if not phone_digits(number):
        frappe.throw("Set a valid WhatsApp number on this patient.")
    if flt(visit.paid_amount) <= 0:
        frappe.throw("Record a payment before sending its receipt.")

    details = receipt_details(doc, visit)
    try:
        gateway = OpenWA()
        return gateway.send_pdf(
            number, render_receipt_pdf(details), f"Receipt-{doc.name}-{visit.visit_date}.pdf",
            receipt_caption(details),
        )
    except GatewayError as exc:
        frappe.throw(str(exc))


def receipt_details(doc, visit):
    def money(amount):
        amount = flt(amount, 2)
        precision = 0 if amount.is_integer() else 2
        return "₹" + fmt_money(amount, precision=precision, format="#,##,###.##")

    lines = []
    names = medicine_names(doc.visit_medicines)
    for rows, field in ((doc.visit_treatments, "treatment"), (doc.visit_medicines, "item")):
        for row in rows:
            if row.visit_no != visit.visit_no or not (label := row.get(field)):
                continue
            if field == "treatment" and row.tooth_no:
                label += f" (tooth {row.tooth_no})"
            if field == "item":
                label = names.get(label) or label
                if row.dosage:
                    label += f", {row.dosage}"
                if row.days:
                    label += f", {row.days} days"
                if flt(row.amount) <= 0:
                    lines.append((label, ""))
                    continue
            if flt(row.qty) > 1:
                label += f" × {flt(row.qty):g}"
            lines.append((label, money(row.amount)))
    return {
        "clinic_name": frappe.db.get_single_value("Dental Clinic Settings", "clinic_name")
        or "Gupta Dental Clinic & Implant Center",
        "patient_label": f"{doc.full_name} ({doc.name})",
        "date": formatdate(visit.visit_date, "dd MMM yyyy"),
        "items": lines,
        "discount": money(visit.discount) if flt(visit.discount) else None,
        "total": money(visit.net_amount),
        "paid": money(visit.paid_amount),
        "due": money(visit.balance) if flt(visit.balance) > 0 else None,
        "next_visit": formatdate(visit.next_visit_date, "dd MMM yyyy") if visit.next_visit_date else None,
    }


def render_receipt_pdf(details):
    logo = Path(frappe.get_app_path("gupta_dental")) / "public" / "gupta_dental_logo.png"
    image = "data:image/png;base64," + b64encode(logo.read_bytes()).decode("ascii")
    html = frappe.render_template("gupta_dental/templates/whatsapp_receipt.html", {**details, "logo": image})
    return render_patient_pdf(html, embedded_image=image)


def receipt_caption(receipt):
    lines = [receipt["clinic_name"], f"Receipt for {receipt['patient_label']}", f"Date: {receipt['date']}"]
    charges = [f"{name}: {amount}" if amount else name for name, amount in receipt["items"]]
    totals = [f"{label}: {receipt[key]}" for label, key in (
        ("Discount", "discount"), ("Total", "total"), ("Paid", "paid"),
        ("Due", "due"), ("Next visit", "next_visit"),
    ) if receipt[key]]
    complete = "\n".join([*lines, "", *charges, "", *totals])
    # OpenWA caps document captions. All charges still appear in the PDF.
    return complete if len(complete) <= 1024 else "\n".join([*lines, "", *totals, "", "See attached receipt."])


def send_text(number, text):
    try:
        return OpenWA().send_text(number, text)
    except GatewayError as exc:
        frappe.throw(str(exc))
