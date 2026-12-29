# Gupta Dental prescription and treatment summary

## Deploy on Frappe v16

1. Back up the target site and its files. Record the current app revision. Run the test suite on a separate test site.
2. Deploy all files listed below together. Keep the original public/gupta_dental_logo.png. Check that patched wkhtmltopdf, the existing WeasyPrint installation, and DejaVu Sans are available to the workers. The app embeds Noto Sans Gujarati from public/fonts. Deploy both TTF files with their license. Regenerate old PDFs to get the embedded fonts.
3. Run the following from the bench directory. Replace SITE and TEST_SITE with the correct site names.

```sh
bench --site SITE backup --with-files
bench --site SITE migrate
bench build --app gupta_dental
bench --site SITE clear-cache
bench restart
bench --site TEST_SITE run-tests --app gupta_dental
```

4. Check the clinic details and doctor profiles. Print a sample in Desk and on the phone. Check that Gujarati text, totals, page breaks and signatures are correct. Check that the prescription has no medicine prices or consent fields.
5. If deployment fails, restore the saved app revision and the matching database and files from the backup before accepting new entries.

Migration adds optional fields to existing DocTypes and installs Gupta Dental Receipt. It does not import clinical instructions, change the accounting logic or delete consent files.

## Use in Desk

Open Dental Patient and save the visit. Use Visit PDF to select a saved visit. Print → Gupta Dental Receipt uses the latest visit by date and row order. Only the selected visit appears. The case number is its visit ID. A patient without visits gets an identity sheet and the same reverse sheet. The three printed names come from the supplied clinic stationery. To replace them, set dental_header_doctors to an ordered list of names in site_config.json. The visit identifies the treating doctor separately.

The second page contains the fixed blank work register and Gujarati text transcribed from the clinic sheet. It is independent of visit-specific approved aftercare. Verify this standard text with the clinic before deployment. Mobile and WhatsApp insert the sheet after the first rendered page. Desk reserves the front for a summary on long visits and continues details after the sheet.

Set Print Phone and Print Address in Dental Clinic Settings to override the clinic stationery. The address falls back to the clinic address, then the supplied Vadali address. The two supplied contact numbers are the default print numbers.

Enter aftercare on each relevant treatment row, for example extraction, root canal, implant, braces, dentures or hygiene. The treating doctor must review the saved visit and select Approve Prescription. Changes to the clinical record clear approval. Clinical notes are patient-facing on the prescription. WhatsApp receipts omit assessments, alerts, aftercare and signature images.

The app stores balances and payment status on Dental Patient Visit. There is no linked Sales Invoice or tax breakdown in this schema. Visit total includes all charges after discount. Only treatment rows show prices. The payment method comes from payments explicitly linked to the visit.

## Doctor verification

The user name comes from the visit's consulting doctor. An administrator must verify credentials before adding a profile under dental_verified_doctors in the private site_config.json. Use the exact User ID as the key. Leave missing values empty. This example disables credentials and signatures.

```json
{
  "dental_verified_doctors": {
    "USER_ID": {
      "verified": false,
      "qualification": "",
      "registration": "",
      "signature_authorized": false,
      "signature": ""
    }
  }
}
```

Set verified to true only after verification. With the doctor's authorization, store a PNG of up to 300000 bytes in sites/SITE/private/dental_signatures/, set signature to its filename and set signature_authorized to true. Restart the workers. Only approved visits can show the image. This is a printed image, not a cryptographic PDF signature.

## Mobile API

Use authenticated POST requests with JSON. The existing response still contains filename, mime_type and file_base64. Decode the bytes as a PDF for device preview, download, print and native share. No public link is needed.

```http
POST /api/method/gupta_dental.api.patient.download_pdf
{"name":"GDC-00001","visit_no":"VISIT_ID"}
```

Omit visit_no to print the latest visit. A previous name-only download included patient history. Use the desired visit ID for historical documents.

The existing patient.save data object also accepts blood_group and allergies. The existing visit.save method accepts these optional fields. Send the complete treatment and medicine lists when updating an existing visit. Use the exact recorded dose and timing. Three-part numeric doses such as 1-0-1 fill morning, afternoon and evening on the printout. Explicit timing, frequency and SOS take priority. The saved dosage stays unchanged.

```http
POST /api/method/gupta_dental.api.visit.save
{
  "patient":"GDC-00001",
  "consulting_doctor":"USER_ID",
  "treatments":[{"treatment":"TREATMENT_ID","qty":1,"rate":500,"treatment_status":"Completed","aftercare":""}],
  "medicines":[{"item":"ITEM_ID","dosage":"","generic_name":"","strength":"","dose_unit":"","medicine_type":"","route":"","morning":"","afternoon":"","evening":"","night":"","timing":"","frequency":"","food":"","days":0,"duration":"","sos":0,"instructions":""}],
  "clinical":{"medical_history":"","surgical_history":"","dental_history":"","examination":"","advice":"","treatment_plan":"","appointment_time":"10:30:00","followup_purpose":"","followup_instructions":""},
  "next_visit_date":"2027-01-05"
}
```

Timing fields accept text including fractions and units. Duration overrides days. Food accepts free text. Before food, After food, With food, Empty stomach and Bedtime get Gujarati translations. The existing save API keeps its billing fields for mobile compatibility.

The treating doctor can approve a saved visit using the latest patient modified timestamp. Reload and review the visit if the timestamp has changed.

```http
POST /api/method/gupta_dental.api.visit.approve_prescription
{"patient":"GDC-00001","visit_no":"VISIT_ID","modified":"TIMESTAMP_FROM_PATIENT_GET"}
```

## Files in this change

- PRESCRIPTION.md
- gupta_dental/api/patient.py
- gupta_dental/api/utils.py
- gupta_dental/api/visit.py
- gupta_dental/api/whatsapp.py
- gupta_dental/gupta_dental/doctype/dental_clinic_settings/dental_clinic_settings.json
- gupta_dental/gupta_dental/doctype/dental_patient/dental_patient.js
- gupta_dental/gupta_dental/doctype/dental_patient/dental_patient.json
- gupta_dental/gupta_dental/doctype/dental_patient/dental_patient.py
- gupta_dental/gupta_dental/doctype/dental_patient_visit/dental_patient_visit.json
- gupta_dental/gupta_dental/doctype/dental_visit_medicine/dental_visit_medicine.json
- gupta_dental/gupta_dental/doctype/dental_visit_treatment/dental_visit_treatment.json
- gupta_dental/gupta_dental/print_format/__init__.py
- gupta_dental/gupta_dental/print_format/gupta_dental_receipt/__init__.py
- gupta_dental/gupta_dental/print_format/gupta_dental_receipt/gupta_dental_receipt.json
- gupta_dental/public/dental_watermark.png
- gupta_dental/public/fonts/NotoSansGujarati-Regular.ttf
- gupta_dental/public/fonts/NotoSansGujarati-Bold.ttf
- gupta_dental/public/fonts/NotoSansGujarati-LICENSE.txt
- gupta_dental/services/approval.py
- gupta_dental/services/prescription.py
- gupta_dental/templates/dental_back.html
- gupta_dental/templates/dental_reverse.html
- gupta_dental/templates/dental_case.html
- gupta_dental/templates/dental_footer.html
- gupta_dental/templates/dental_header.html
- gupta_dental/templates/dental_print.css
- gupta_dental/templates/dental_rx.html
- gupta_dental/templates/patient_summary.html
- gupta_dental/templates/receipt_layout.html
- gupta_dental/templates/whatsapp_receipt.html
- gupta_dental/tests/test_mobile_170.py
- gupta_dental/tests/test_mobile_180.py
- gupta_dental/tests/test_prescription.py

## Local verification

The local clinic site was migrated. Checks covered the authenticated Python download method, concurrent calls with separate test patients, the Desk PDF renderer, long tables, selected visits, optional fields, Gujarati text, approval changes, Guest denial and saved visit payment states. The sample uses fictional data.

The instruments start halfway down the clinical page. Desk repeats the pattern behind the printable content and can leave white space below the closing section on a short final page. The full clinic header appears once. Clinical table headings repeat. The fixed reverse has no patient identifiers or watermark.

Device print and share, live message delivery, physical paper output, real doctor signatures and production deployment were not tested.
