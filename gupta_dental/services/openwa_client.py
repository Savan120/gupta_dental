import re
from base64 import b64encode

import frappe
import requests

from gupta_dental.gupta_dental.doctype.dental_openwa_settings.dental_openwa_settings import (
    get_connection,
)
from .phone import phone_digits

TEMPLATE_CACHE = "dental-openwa:templates"


class GatewayError(Exception):
    pass


class OpenWA:
    def __init__(self):
        self.url, self.session, self.key = get_connection()
        if not all((self.url, self.session, self.key)):
            raise GatewayError("WhatsApp is not connected.")
        self.session = path_id(self.session)

    def request(self, method, path="", *, body=None, session_path=True):
        prefix = f"/sessions/{self.session}" if session_path else ""
        try:
            response = requests.request(
                method,
                f"{self.url}/api{prefix}{path}",
                json=body,
                headers={"X-API-Key": self.key},
                timeout=15,
                allow_redirects=False,
            )
            if 200 <= response.status_code < 300:
                return response.json() if response.content else {}
            if response.status_code in (401, 403):
                raise GatewayError(
                    "Check the WhatsApp Operator key and its permissions."
                )
            if response.status_code == 409:
                raise GatewayError(
                    "WhatsApp cannot complete this action in its current state."
                )
            if response.status_code == 404:
                raise GatewayError(
                    "The WhatsApp session or requested item was not found."
                )
        except requests.RequestException, ValueError:
            pass
        raise GatewayError("WhatsApp could not complete the request. Try again.")

    def send_text(self, number, text):
        digits = phone_digits(number)
        if not digits:
            frappe.throw("Set a valid WhatsApp number with its country code.")
        if not text.strip() or len(text) > 4096:
            frappe.throw("Enter a message between 1 and 4096 characters.")
        self.request(
            "POST",
            "/messages/send-text",
            body={
                "chatId": f"{digits}@c.us",
                "text": text,
                "linkPreview": False,
            },
        )
        return {"submitted": True}

    def list_templates(self):
        rows = self.request("GET", "/templates")
        return [template_payload(row) for row in rows]

    def send_pdf(self, number, pdf, filename, caption):
        digits = phone_digits(number)
        if not digits:
            frappe.throw("Set a valid WhatsApp number with its country code.")
        self.request("POST", "/messages/send-document", body={
            "chatId": f"{digits}@c.us",
            "base64": b64encode(pdf).decode("ascii"),
            "mimetype": "application/pdf",
            "filename": filename,
            "caption": caption[:1024],
        })
        return {"submitted": True}


def cached_templates(client=None):
    try:
        client = client or OpenWA()
        key = f"{TEMPLATE_CACHE}:{client.url}:{client.session}"
        cached = frappe.cache.get_value(key)
        if cached is not None:
            return cached
        rows = {row["name"]: row for row in client.list_templates()}
        frappe.cache.set_value(key, rows, expires_in_sec=300)
        return rows
    except GatewayError:
        return {}


def clear_templates(client):
    frappe.cache.delete_value(f"{TEMPLATE_CACHE}:{client.url}:{client.session}")


def path_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise GatewayError("Enter a valid WhatsApp session or template ID.")
    return value


def template_payload(row):
    return {
        field: row.get(field) for field in ("id", "name", "header", "body", "footer")
    }
