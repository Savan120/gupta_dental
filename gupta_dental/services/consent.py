from base64 import b64decode
from binascii import Error
from copy import copy

import frappe
from werkzeug.utils import secure_filename

MAX_BYTES = 5 * 1024 * 1024
SIGNATURES = (
    (b"%PDF-", "pdf", "application/pdf"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
)


def file_type(content):
    for signature, extension, mime in SIGNATURES:
        if content.startswith(signature):
            return extension, mime
    frappe.throw("Upload a JPEG, PNG or PDF consent form.")


def store(doc, filename, encoded):
    if len(encoded) > 4 * ((MAX_BYTES + 2) // 3):
        frappe.throw("Consent forms cannot exceed 5 MB.")
    try:
        content = b64decode(encoded, validate=True)
    except (Error, ValueError):
        frappe.throw("Invalid consent form encoding.")
    if len(content) > MAX_BYTES:
        frappe.throw("Consent forms cannot exceed 5 MB.")
    extension, _ = file_type(content)
    stem = secure_filename(filename).rsplit(".", 1)[0][:90] or "consent"
    attachment = frappe.get_doc(
        doctype="File", file_name=f"{stem}.{extension}", content=content, is_private=1,
        attached_to_doctype=doc.doctype, attached_to_name=doc.name, attached_to_field="consent_form",
    )
    # Keep original signed images byte-for-byte. Never mutate shared System Settings.
    frappe.get_system_settings("strip_exif_metadata_from_uploaded_images")
    settings = frappe.local.system_settings
    try:
        if extension == "jpg":
            frappe.local.system_settings = copy(settings)
            frappe.local.system_settings.strip_exif_metadata_from_uploaded_images = 0
        attachment.insert()
    except frappe.DuplicateEntryError:
        attachment = frappe.get_doc("File", attachment.duplicate_entry)
    finally:
        frappe.local.system_settings = settings
    doc.consent_form = attachment.file_url
    doc.consent_uploaded_on = frappe.utils.now_datetime()
    doc.consent_uploaded_by = frappe.session.user
    doc.save()


def current(doc):
    name = doc.consent_form and frappe.db.get_value("File", {
        "attached_to_doctype": doc.doctype, "attached_to_name": doc.name,
        "file_url": doc.consent_form, "is_private": 1,
    }, "name", order_by="creation desc")
    if not name:
        frappe.throw("No private consent form found.", frappe.DoesNotExistError)
    return frappe.get_doc("File", name)


def metadata(doc):
    if not doc.consent_form:
        return None
    return {
        "filename": current(doc).file_name,
        "uploaded_on": str(doc.consent_uploaded_on)[:10] if doc.consent_uploaded_on else None,
        "uploaded_by_name": frappe.db.get_value("User", doc.consent_uploaded_by, "full_name")
        if doc.consent_uploaded_by else "",
    }
