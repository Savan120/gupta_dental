import base64
import binascii
import re
from io import BytesIO
from zipfile import BadZipFile, ZipFile

import frappe
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from gupta_dental.install import REPORT_ROLES, ROLE

from .utils import IDENTITY, PATIENT

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
EXPORT_LIMIT = 20000
EXPORT_FIELDS = ("name", *IDENTITY, "created_by_name", "owner")


@frappe.whitelist(methods=["GET", "POST"])
def template():
    check_excel_role()
    return workbook_payload("patient-import-template.xlsx", IDENTITY)


@frappe.whitelist(methods=["GET", "POST"])
def export_patients():
    check_excel_role()
    rows = frappe.get_list(PATIENT, fields=list(EXPORT_FIELDS), order_by="name", page_length=EXPORT_LIMIT + 1)
    if len(rows) > EXPORT_LIMIT:
        frappe.throw(f"Patient export supports up to {EXPORT_LIMIT:,} records per workbook.")
    owners = {row.owner for row in rows if row.owner and not row.created_by_name}
    names = dict(frappe.get_all("User", filters={"name": ["in", list(owners)]},
                                fields=["name", "full_name"], as_list=True)) if owners else {}
    for row in rows:
        row.created_by_name = row.created_by_name or names.get(row.owner) or row.owner
    return workbook_payload("dental-patients.xlsx", EXPORT_FIELDS, rows)


@frappe.whitelist(methods=["POST"])
def import_patients(file_base64: str, dry_run: bool = True):
    check_excel_role()
    frappe.has_permission(PATIENT, "create", throw=True)
    source = read_rows(file_base64)
    if not dry_run:
        # Serialize import applies until the request transaction ends.
        frappe.db.get_value("Role", ROLE, "name", for_update=True)
    existing = frappe.get_list(PATIENT, fields=["first_name", "last_name", "phone"], page_length=0)
    seen = {patient_key(row) for row in existing}
    errors, skipped, ready = [], [], []
    for index, cells in source:
        try:
            row = parse_row(cells)
            key = patient_key(row)
            if cells.get("name") or key in seen:
                skipped.append({"row": index, "reason": "Existing patient ID or matching name and phone."})
                continue
            doc = frappe.get_doc(doctype=PATIENT, **row)
            if not dry_run:
                frappe.db.savepoint("dental_import_row")
                doc.insert()
            seen.add(key)
            ready.append(index)
        except ValueError as exc:
            errors.append({"row": index, "reason": str(exc)})
        except frappe.ValidationError:
            if not dry_run:
                frappe.db.rollback(save_point="dental_import_row")
            errors.append({"row": index, "reason": "Patient validation failed. Check the values."})
    return {"dry_run": dry_run, "rows": len(source), "valid": len(ready),
            "created": 0 if dry_run else len(ready), "skipped": skipped, "errors": errors}


def check_excel_role():
    frappe.only_for(REPORT_ROLES)


def read_rows(encoded):
    if len(encoded) > (MAX_BYTES + 2) // 3 * 4:
        frappe.throw("Choose an Excel workbook up to 5 MB.")
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_BYTES:
            raise ValueError
        with ZipFile(BytesIO(data)) as archive:
            if sum(part.file_size for part in archive.infolist()) > 40 * 1024 * 1024:
                raise ValueError
        book = load_workbook(BytesIO(data), read_only=True, keep_links=False)
    except (BadZipFile, binascii.Error, ValueError, KeyError, OSError, SyntaxError):
        frappe.throw("Choose a valid .xlsx workbook of up to 5 MB.")
    try:
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(max_col=len(EXPORT_FIELDS) + 1)
        headers = [str(cell.value or "").strip().lower() for cell in next(rows, ())]
        columns = {header: index for index, header in enumerate(headers) if header}
        if len(columns) != sum(bool(header) for header in headers) or "first_name" not in columns:
            frappe.throw("Use the patient import template with unique column names.")
        records = []
        for row_no, cells in enumerate(rows, 2):
            if row_no > MAX_ROWS + 1:
                frappe.throw(f"Import supports up to {MAX_ROWS:,} rows per workbook.")
            if any(cell.value is not None for cell in cells):
                records.append((row_no, {field: cells[index].value for field, index in columns.items()
                                         if field in EXPORT_FIELDS}))
        return records
    finally:
        book.close()


def parse_row(cells):
    values = {field: str(cells[field]).strip() for field in IDENTITY if cells.get(field) not in (None, "")}
    if not values.get("first_name") or not values.get("phone"):
        raise ValueError("First name and phone are required.")
    if not 7 <= len(re.sub(r"[^0-9]", "", values["phone"])) <= 15:
        raise ValueError("Enter a valid phone number.")
    for field, value in values.items():
        if value.startswith("=") or len(value) > (2000 if field in {"medical_alert", "address"} else 140):
            raise ValueError("Remove formulas or shorten the field values.")
    if values.get("gender", "") not in {"", "Female", "Male", "Other"}:
        raise ValueError("Choose Female, Male or Other for gender.")
    if "age" in values:
        age = values["age"]
        if not re.fullmatch(r"[0-9]{1,3}", age) or int(age) > 150:
            raise ValueError("Enter a whole-number age from 0 to 150.")
        values["age"] = int(age)
    return values


def patient_key(row):
    name = " ".join(f"{row.get('first_name') or ''} {row.get('last_name') or ''}".casefold().split())
    phone = re.sub(r"[^0-9]", "", row.get("phone") or "")
    if len(phone) == 12 and phone.startswith("91"):
        phone = phone[2:]
    return name, phone


def workbook_payload(filename, fields, rows=()):
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Patients")
    sheet.freeze_panes = "A2"
    for index, field in enumerate(fields, 1):
        sheet.column_dimensions[get_column_letter(index)].width = max(16, len(field) + 4)
    sheet.append([literal_cell(sheet, field, header=True) for field in fields])
    for row in rows:
        sheet.append([literal_cell(sheet, row.get(field)) for field in fields])
    stream = BytesIO()
    book.save(stream)
    return {"filename": filename, "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "file_base64": base64.b64encode(stream.getvalue()).decode("ascii")}


def literal_cell(sheet, value, header=False):
    from openpyxl.cell import WriteOnlyCell

    cell = WriteOnlyCell(sheet, value=value)
    if isinstance(value, str):
        cell.data_type = "s"
    if header:
        cell.font = Font(bold=True)
    return cell
