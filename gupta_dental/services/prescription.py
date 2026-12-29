"""Selected-visit print data. Never pass medicine billing or attachment fields to a template."""
import re
from base64 import b64encode
from functools import lru_cache
from pathlib import Path

import frappe
from frappe.utils import flt, fmt_money, formatdate, format_time

from gupta_dental.api.utils import medicine_names

RX_FIELDS = tuple("generic_name strength dose_unit medicine_type route morning afternoon evening night food timing frequency duration sos instructions".split())
VISIT_FIELDS = tuple("medical_history surgical_history dental_history examination advice treatment_plan appointment_time followup_purpose followup_instructions".split())
CARE_FIELDS = ("treatment_status", "aftercare")
ASSESSMENT = (
    ("chief_complaint", "Chief complaint"), ("medical_history", "Medical history"),
    ("surgical_history", "Surgical history"), ("dental_history", "Dental history"),
    ("examination", "Clinical examination"), ("diagnosis", "Diagnosis"),
    ("advice", "Treatment advice"), ("treatment_plan", "Treatment plan"), ("notes", "Clinical notes"),
)
FOOD = {"before food": "જમ્યા પહેલાં", "after food": "જમ્યા પછી", "with food": "જમવાની સાથે",
        "empty stomach": "ખાલી પેટે", "bedtime": "સૂતી વખતે"}


def clean(value):
    text = str(value).strip() if value is not None else ""
    return "" if text.lower() in ("none", "null", "undefined", "nan") else text


def money(amount):
    number = flt(amount, 2)
    return "₹" + fmt_money(number, precision=0 if number.is_integer() else 2, format="#,##,###.##")


@lru_cache(maxsize=2)
def image(name):
    path = Path(frappe.get_app_path("gupta_dental", "public", name))
    return "data:image/png;base64," + b64encode(path.read_bytes()).decode("ascii")


@lru_cache(maxsize=1)
def gujarati_fonts():
    folder = Path(frappe.get_app_path("gupta_dental", "public", "fonts"))
    return {
        weight: "data:font/ttf;base64," + b64encode((folder / f"NotoSansGujarati-{style}.ttf").read_bytes()).decode("ascii")
        for weight, style in ((400, "Regular"), (700, "Bold"))
    }


def doctor_profile(user, approved):
    profile = (frappe.conf.get("dental_verified_doctors") or {}).get(user, {})
    doctor = frappe._dict(name=clean(frappe.db.get_value("User", user, "full_name")) if user else "")
    if doctor.name and profile.get("verified") is True:
        doctor.qualification = clean(profile.get("qualification"))
        doctor.registration = clean(profile.get("registration"))
        if approved and profile.get("signature_authorized") is True and profile.get("signature"):
            folder = Path(frappe.get_site_path("private", "dental_signatures")).resolve()
            path = (folder / profile["signature"]).resolve()
            if path.parent == folder and path.is_file() and path.stat().st_size <= 300000:
                data = path.read_bytes()
                if data.startswith(b"\x89PNG\r\n\x1a\n"):
                    doctor.signature = "data:image/png;base64," + b64encode(data).decode("ascii")
    return doctor


def prescription(doc, visit, *, receipt=False):
    settings = frappe.db.get_singles_dict("Dental Clinic Settings")
    title = clean(settings.get("clinic_name"))
    key = visit.visit_no if visit else None
    treatments = [r for r in doc.visit_treatments if key and r.visit_no == key]
    medicines = [r for r in doc.visit_medicines if key and r.visit_no == key]
    names = medicine_names(medicines)
    user = visit.consulting_doctor if visit else doc.consulting_doctor
    approved = bool(visit and user and visit.approved_by == user and not receipt)
    patient = frappe._dict({k: clean(doc.get(k)) for k in ("name", "full_name", "gender", "phone", "address")})
    patient.age = doc.age if flt(doc.age) > 0 else ""
    if not receipt:
        patient.update({k: clean(doc.get(k)) for k in ("blood_group", "allergies", "medical_alert")})
    data = frappe._dict(
        fonts=gujarati_fonts(),
        logo=image("gupta_dental_logo.png"), watermark=image("dental_watermark.png"),
        header_doctors=frappe.conf.get("dental_header_doctors") or (
            "Dr. Ankur Gupta", "Dr. Mrinal Gupta", "Dr. Daksh J. Patel",
        ),
        clinic_name=title if title and title != "Dental Clinic" else "Gupta Dental Clinic & Implant Center",
        address=clean(settings.get("print_address")) or clean(settings.get("address"))
        or "J.V. Market, Above New SBI Bank, Vadali (S.K.) – 383235",
        phone=clean(settings.get("print_phone")) or "8128165784  ·  9998000110",
        patient=patient, patient_label=f"{patient.full_name} ({doc.name})",
        doctor=doctor_profile(user, approved), receipt=receipt, reference=key or doc.name,
        date=formatdate(visit.visit_date, "dd MMM yyyy") if visit and visit.visit_date else "",
        assessment=[], procedures=[], medicines=[], care=[], items=[], next_visit="", discount="", due="",
        total="", paid="", status="", methods="", subtotal="", followup=[],
    )
    for row in treatments:
        label, tooth = clean(row.treatment), clean(row.tooth_no)
        data.procedures.append((label, tooth, f"{flt(row.qty):g}", clean(row.treatment_status), money(row.amount)))
        data["items"].append((label + (f" (tooth {tooth})" if tooth else ""), money(row.amount)))
        if approved and label and clean(row.aftercare):
            data.care.append((label, clean(row.aftercare)))
    for row in medicines:
        rx = medicine_data(row, names)
        data.medicines.append(rx)
        data["items"].append((rx.name, ""))
    data.has_night = any(rx.night for rx in data.medicines)
    data.has_food = any(rx.food for rx in data.medicines)
    data.has_status = any(row[3] for row in data.procedures)
    if not visit:
        return data
    if not receipt:
        data.assessment = [(label, clean(visit.get(k))) for k, label in ASSESSMENT if clean(visit.get(k))]
    if visit.next_visit_date:
        data.next_visit = formatdate(visit.next_visit_date, "dd MMM yyyy")
        data.followup = [v for v in (format_time(visit.appointment_time, "hh:mm a") if visit.appointment_time else "",
                                     data.doctor.name, clean(visit.followup_purpose), clean(visit.followup_instructions))
                         if v and not receipt]
    data.subtotal = money(sum(flt(r.amount) for r in treatments)) if treatments else ""
    data.discount = money(visit.discount) if visit.discount else ""
    data.total, data.paid, data.due = map(money, (visit.net_amount, visit.paid_amount, visit.balance))
    data.status = clean(visit.payment_status)
    data.methods = ", ".join(dict.fromkeys(clean(p.mode) for p in doc.payments if p.visit_no == key and clean(p.mode)))
    data.split_front = needs_continuation(data)
    return data


def needs_continuation(data):
    # Keep room for the reverse sheet when printing long visits with wkhtmltopdf.
    lines = sum(1 + len(text) // 78 + text.count("\n") for _, text in data.assessment + data.care)
    lines += sum(2 + len(row[0]) // 28 + len(row[1]) // 12 for row in data.procedures)
    lines += sum(3 + len(rx.name) // 15 + len(rx.details) // 60 + bool(rx.details) for rx in data.medicines)
    return lines > 31


def medicine_data(row, names):
    rx = frappe._dict({key: clean(row.get(key)) for key in RX_FIELDS})
    rx.name = clean(names.get(row.item)) or clean(row.item)
    rx.dose = clean(row.dosage)
    # Only expand the clinic's explicit morning-afternoon-evening notation.
    slots = ("morning", "afternoon", "evening", "night")
    if not any(rx[k] for k in slots) and not (rx.frequency or rx.timing or row.sos in (1, "1")):
        doses = re.split(r"\s*[-–]\s*", rx.dose)
        if len(doses) == 3 and all(re.fullmatch(r"(?:\d+(?:\.\d+)?|\d+/[1-9]\d*|[¼½¾])", dose) for dose in doses):
            rx.morning, rx.afternoon, rx.evening = doses
    rx.duration = rx.duration or (f"{row.days} days" if row.days and row.days > 0 else "")
    rx.food_gu = FOOD.get(rx.food.lower(), "")
    rx.details = " · ".join(filter(None, [rx.medicine_type, rx.route, rx.frequency, rx.timing,
                                         "SOS / As needed" if row.sos in (1, "1") else "", rx.instructions]))
    return rx


def render_pdf(data):
    from gupta_dental.api.patient import render_patient_pdf

    template = "whatsapp_receipt" if data.receipt else "patient_summary"
    html = frappe.render_template(f"gupta_dental/templates/{template}.html", {"d": data})
    return render_patient_pdf(html, embedded_image=(data.logo, data.watermark, data.doctor.signature))
