import gzip
import os
import shutil
import unicodedata
from datetime import date
from urllib.parse import unquote

import frappe
from frappe.utils import add_days, now, now_datetime

LOGIN = "Dental Login Detail"


def details():
    request = getattr(frappe.local, "request", None)
    label = unquote(request.headers.get("X-Gupta-Device", "")[:1200]) if request else ""
    device = "".join(c for c in label if not unicodedata.category(c).startswith("C"))[:100]
    ip = getattr(frappe.local, "request_ip", "") or ""
    if request and "," in request.headers.get("X-Forwarded-For", ""):
        ip = ""
    return {"device": device, "ip_address": ip, "location": locate(ip)}


def database():
    return frappe.get_site_path("private", "dbip-city-lite.mmdb")


def locate(ip):
    if not ip or not os.path.isfile(database()):
        return ""
    try:
        import maxminddb

        with maxminddb.open_database(database()) as reader:
            record = reader.get(ip) or {}
        parts = [record.get("city"), (record.get("subdivisions") or [{}])[0], record.get("country")]
        return ", ".join(part["names"]["en"] for part in parts if part and part.get("names", {}).get("en"))
    except Exception:
        return ""


def refresh():
    import maxminddb
    import requests

    url = f"https://download.db-ip.com/free/dbip-city-lite-{date.today():%Y-%m}.mmdb.gz"
    temp = database() + ".tmp"
    try:
        with requests.get(url, stream=True, timeout=60) as response:
            response.raise_for_status()
            with gzip.GzipFile(fileobj=response.raw) as source, open(temp, "wb") as target:
                shutil.copyfileobj(source, target)
        with maxminddb.open_database(temp) as reader:
            reader.metadata()
        os.replace(temp, database())
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def record(user):
    values = dict(last_login_on=now(), **details())
    if frappe.db.exists(LOGIN, user):
        frappe.db.set_value(LOGIN, user, values)
    else:
        frappe.get_doc(doctype=LOGIN, user=user, **values).insert(ignore_permissions=True)


def expire():
    for doctype, field in [(LOGIN, "last_login_on"), ("Dental User Request", "requested_on")]:
        frappe.db.set_value(doctype, {field: ["<", add_days(now_datetime(), -90)], "ip_address": ["!=", ""]},
                            "ip_address", "", update_modified=False)
