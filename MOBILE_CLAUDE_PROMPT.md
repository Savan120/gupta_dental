# Default WhatsApp receipt and PDF

Remove the `Visit <internal ID>` line from the built-in receipt and the receipt PDF. Keep the receipt date on its own line. Keep the patient name and patient ID. If the old saved receipt template inserts a visit reference, stop inserting that line for receipts. Keep the treatment lines, discount, total, paid amount, and next visit from the selected receipt. The next visit date should still appear when available.

Use this layout for the default WhatsApp caption. Fill the values from the selected patient and receipt. Omit the next visit line when the date is blank.

```text
Gupta Dental Clinic & Implant Center
Receipt for Savan Patel (GDC-00001)
Date: 25 Dec 2026

Braces Adjustment: ₹2,500
Complete Denture: ₹659
Composite Filling: ₹4,338
Consultation: ₹200

Discount: ₹500
Total: ₹7,197
Paid: ₹7,197
Next visit: 28 Dec
```

On the selected visit, label the action **Send Receipt on WhatsApp**. One tap must submit the receipt to the patient's saved number through ERPNext. Do not launch WhatsApp, a share sheet, or a `wa.me` link. Disable the button while the request is running to prevent duplicate taps.

Use the saved ERPNext origin and the authenticated JSON API.

```http
POST /api/method/gupta_dental.api.whatsapp.send_receipt
Authorization: token API_KEY:API_SECRET
Content-Type: application/json

{"patient":"GDC-00001","visit_no":"<selected visit internal ID>"}
```

Keep the visit ID in the API body only. ERPNext builds the receipt caption and a receipt-only PDF. It submits the PDF through OpenWA to the patient's saved WhatsApp number, or their saved phone number if WhatsApp Number is blank. On `message.submitted === true`, show **Receipt submitted to WhatsApp**. On error, show the server message and leave retry to the user. Do not automatically send again after a timeout because WhatsApp may already have accepted the receipt.

The endpoint exists in the local Gupta Dental backend. Deploy it before enabling this feature against the live ERPNext server. Until then, show that receipt sending needs a server update. Do not silently open WhatsApp or fall back to text-only sending.

ERPNext renders the branded A4 receipt. It uses the clinic logo, a navy divider, right-aligned amounts, and a green Paid total. Long item names wrap. Extra items continue onto the next page, and totals appear once after the last item. The Android app uses the same API and does not build its own PDF.
