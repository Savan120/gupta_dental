# Claude prompt for Gupta Dental Android

Update the Android source project for Gupta Dental 1.0.0. Use the existing Android project and edit the WebView assets under `app/src/main/assets/www/`. The APK provides a reference build. Build and test from source. Use the existing signing configuration, keep signing credentials outside the source tree, and increment `versionCode`.

## Mobile changes

1. In `js/api.js`, add guest POST helpers that take the server origin directly. Add a password plus WhatsApp code flow to the login screen in `js/screens.js`. Send the username and password to `whatsapp.request_otp`. Keep the returned challenge in memory. Submit the six-digit code as a string to `whatsapp.verify_otp`. Persist the server and token only after verification. Show a five-minute expiry and a 60-second resend timer. Ask for the password again when resending. Keep a password-only option when the server permits it. Never log passwords, codes or tokens. Store the token through Android secure storage if available.
2. In `js/screens.js`, use the receipt layout and PDF sharing flow below. Keep due and appointment reminders as text through `whatsapp.send_patient_message`. Pass the patient document name and composed reminder text, then show “Submitted to WhatsApp” on success.
3. In Settings, show Google Drive Backup only when `auth.access` returns `can_manage_drive: true`. Owner and Doctor have this access. Show connection, schedule, retention, progress and backup history. Open the OAuth URL in the system browser, then refresh status when the app resumes. Poll status while queued or running. Open the download URL in the system browser. Show clear states for disconnected, failed and complete. Confirm before disconnecting. There is no mobile restore endpoint.
4. In `js/screens.js` and `js/visit.js`, group `visit_treatments` and `visit_medicines` by `visit_no` to build each visit's `treatments` and `medicines`. Compare visit IDs as strings and use the last visit row after creation. Send first-payment retries with the same `payment.client_ref`. Send collection retries with the same top-level `client_ref`. Omit `allow_advance`.
5. Refresh `catalog.get_catalog` after saving a treatment or creating a medicine. Those write methods return a single record. Use the returned medicine `name` as its Item ID. Read the clinic contact fields from `clinic.phone` and `clinic.address`.
6. Adapt the live dashboard rendering to the server fields listed below. The demo payload has extra keys. Preserve the demo experience. For the live home screen, fetch recent patients through `patient.get_list` and render the server totals. Show Cash Flow only when `auth.access` returns `can_view_cash_flow: true`. For the live cash-flow screen, chart `daily` and `by_mode`. Show a useful empty state and do not fill unavailable metrics with fabricated values.
7. In Settings, show **Staff Users** when `auth.access` returns `can_manage_staff: true`. This is the Owner role. Use a searchable, paginated list and a separate form. Create users with email, first name, last name, WhatsApp mobile number, initial password, roles, and Active status. Use the roles returned by the server. Require exactly one role. Display Dental Clinic Owner, Dental Clinic Doctor, and Dental Clinic Staff as Owner, Doctor, and Staff. Keep the email read-only during edits. Hide the password field for existing users. Show read-only accounts when `editable` is false. Use Desk to manage those accounts or reset existing passwords. Never persist initial passwords in the app.
8. On the patient details screen, show **Created by** using `created_by_name`, with `owner` as the fallback. Treat it as read-only. Do not include it in patient save requests. ERPNext records the signed-in creator, including when a manager imports a patient.
9. Add **Import Excel** and **Export Excel** to Patients when `auth.access` returns `can_manage_excel: true`. Owner and Doctor have this access. Use the Android document picker for one `.xlsx` file. Offer the server template. Send the file as raw base64 without a data URL prefix. Preview with `dry_run: true` and show valid, skipped, and error row counts with reasons. After confirmation and only when the file is unchanged, send it again with `dry_run: false`. Show the actual created count and refresh the patient list. The first sheet supports up to 2,000 rows and 5 MB. First name and phone are required. Excel import creates patient profiles. It skips rows with a patient ID or matching name and phone. It does not change visits or payments. Decode export and template responses to bytes, then use Android's file save or share sheet. Keep patient files private unless the user explicitly exports or shares them.

10. Fetch `auth.access` after sign-in and when restoring a saved session. Use its booleans to hide restricted screens. If a restricted call returns 403 after a role change, refresh access and close that screen. Staff can use daily patient, visit, payment, and catalog screens.
11. Add a **Consulting Doctor** picker to patient and visit forms. Load active choices with `doctors.list_doctors` and submit the selected user ID as `consulting_doctor`. Show the doctor's full name. Default a new visit to the patient's current doctor. Keep a saved visit's doctor when editing unless the user changes it.
12. Add **Doctor Report** for Owner and Doctor. Use the visit date range and an optional doctor filter. Show unique patients, visits, billed, collected, and due per doctor. Show patient and visit rows under each doctor. Show **Unassigned** for historical visits without a doctor. Label collected as payments applied to visits in the date range. The date range filters visit dates, and collections can include payments received later. Use Cash Flow for payment-date totals.
13. On Patient Details, add **Download PDF** and **Print PDF** for users who can read that patient. Fetch the PDF from `patient.download_pdf` with the current patient ID. Decode the returned base64 in the native Android layer. For download, use Android's document picker with the returned filename and PDF MIME type. For print, pass the PDF to Android's `PrintManager` with a PDF print adapter that reports the page count, handles requested page ranges, and supports cancellation. Open the system print dialog so the user can select a wireless printer through an enabled Android print service. Use the server's A4 layout. Keep any temporary copy in app-private storage and remove it after the print job finishes or is canceled. Show errors if fetching, saving, or starting the print job fails. Never put the ERPNext token in a PDF URL or send the PDF to a third-party printing service. The server currently uses a default patient summary. A future clinic format can replace it without a mobile API change.

14. In Settings, show **OpenWA Settings** when `auth.access` returns `can_manage_openwa: true`. Load the Gateway URL, Session ID, API key status, and Require WhatsApp OTP toggle from `whatsapp.get_settings`. Use a masked replacement field for the API key. Leave it blank to retain the saved key. Send edits to `whatsapp.save_settings`. Clear the key field after saving or leaving the screen. Keep the key out of app storage and logs. Confirm before enabling mandatory OTP and ask the user to verify live delivery first. Show **Configured** separately from any confirmation that a message arrived. Close the settings screen if the server returns 403.
15. Add **App Lock** under Settings. Use Android's native biometric prompt with device PIN, pattern, or password fallback. Ask the user to authenticate before enabling or disabling App Lock. Save the preference locally and store the ERPNext token with Android Keystore-backed storage. When enabled, cover patient and billing screens on backgrounding and require unlock on return or cold start. Do not show sensitive app content in the recent-apps preview while locked. Keep the app locked after failure, cancellation, or process restart. Provide **Sign out** from the lock screen to clear the saved session and return to ERPNext login. If the phone has no screen lock, explain how to set one up before enabling App Lock. App Lock applies on that phone and does not change ERPNext password or WhatsApp OTP policy.
16. In **OpenWA Settings**, keep the ERPNext Operator key masked by default. Add **Show API Key** and **Copy to Clipboard** for System Managers. Require Android device authentication before showing or copying a key. Add **Hide** and clear the revealed key when the screen closes, the app backgrounds, or App Lock engages. Use Android's sensitive clipboard flag where supported. Show **API key copied** without displaying the key in the confirmation. Keep the key out of persistent app storage and logs. This action is for the session-scoped Operator key. Keep the OpenWA dashboard admin key on the server.

    The current ERPNext settings APIs return key status only. Until ERPNext adds a dedicated System Manager-only reveal endpoint, enable Show and Copy only for a new key the user has typed into the replacement field. For a saved key, show **Key saved** and keep Show and Copy disabled. The reveal endpoint must enforce fresh server-side reauthentication and return the Operator key only on explicit request. Keep it out of the normal settings response.

## Default WhatsApp receipt and PDF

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

Attach a receipt-only PDF by default when staff select **Share Receipt on WhatsApp**. Generate it in Android from the receipt fields above. Do not use the patient-summary PDF as the automatic receipt attachment because it can contain clinical notes and other visits. Show a PDF preview and the intended WhatsApp recipient before sharing. Use an Android `ACTION_SEND` intent with `application/pdf`, a temporary `FileProvider` content URI, read permission, and the receipt caption in `EXTRA_TEXT`. Let staff confirm the recipient in WhatsApp. If WhatsApp drops the caption, offer **Copy Receipt Text**. Keep **Share Text Only** as a separate option. Keep temporary documents in app-private storage and remove them after sharing is complete.

Use Android sharing for the PDF attachment. The existing live OpenWA endpoint sends text, so leave the live ERPNext code and API contract unchanged.

## Exact ERPNext API routes

Use the configured ERPNext HTTPS origin plus the full path. Read successful JSON responses from `message`. Send `Authorization: token API_KEY:API_SECRET` on authenticated calls. Password login and both OTP calls are guest routes. All listed app calls support POST. The callback is GET and Google opens it in the browser.

| Full path | JSON body and response |
|---|---|
| `/api/method/gupta_dental.api.auth.login` | `{usr,pwd}` → `{user,full_name,api_key,api_secret,token,roles,can_manage_staff,can_view_cash_flow,can_manage_excel,can_manage_drive,can_manage_openwa}` when password-only is allowed |
| `/api/method/gupta_dental.api.auth.access` | `{}` → `{roles,can_manage_staff,can_view_cash_flow,can_manage_excel,can_manage_drive,can_manage_openwa}` |
| `/api/method/gupta_dental.api.doctors.list_doctors` | `{}` → array of `{name,full_name}` |
| `/api/method/gupta_dental.api.doctors.report` | `{from_date?,to_date?,doctor?}` → `{from_date,to_date,summary,visits}`. Use user ID or `__unassigned__`. Summary rows contain `doctor,doctor_name,patient_count,visit_count,billed,collected,due`. Visit rows contain `parent,patient_name,visit_no,visit_date,consulting_doctor,doctor_name,net_amount,paid_amount,balance` |
| `/api/method/gupta_dental.api.whatsapp.request_otp` | `{usr,pwd}` → `{challenge,expires_in,resend_after}` |
| `/api/method/gupta_dental.api.whatsapp.verify_otp` | `{challenge,code}` → the same token and access payload as password login |
| `/api/method/gupta_dental.api.whatsapp.send_patient_message` | `{patient,text}` → `{submitted:true}` |
| `/api/method/gupta_dental.api.whatsapp.get_settings` | `{}` → `{gateway_url,session_id,require_whatsapp_otp,has_api_key,configured}`. System Manager only |
| `/api/method/gupta_dental.api.whatsapp.save_settings` | `{gateway_url,session_id,require_whatsapp_otp,api_key?}` → same settings payload. Omit the key to keep it. System Manager only |
| `/api/method/gupta_dental.api.patient.get_list` | `{search,view,start,limit}` → array. View is `all`, `due` or `followup` |
| `/api/method/gupta_dental.api.patient.get` | `{name}` → patient with `visits,visit_treatments,visit_medicines,payments` |
| `/api/method/gupta_dental.api.patient.download_pdf` | `{name}` → `{filename,mime_type,file_base64}`. MIME type is `application/pdf` |
| `/api/method/gupta_dental.api.patient.save` | `{data,name?}` → patient. Omit name on create. Send `data.consulting_doctor` as the User ID |
| `/api/method/gupta_dental.api.visit.save` | `{patient,treatments,medicines,visit_no?,visit_date?,next_visit_date?,chief_complaint?,diagnosis?,notes?,discount?,payment?,consulting_doctor?}` → patient. Optional payment has `amount,mode,reference_no?,client_ref?,payment_date?` |
| `/api/method/gupta_dental.api.visit.delete` | `{patient,visit_no}` → patient |
| `/api/method/gupta_dental.api.payment.collect` | `{patient,amount,mode,visit_no?,reference_no?,client_ref?,payment_date?}` → patient |
| `/api/method/gupta_dental.api.payment.delete` | `{patient,payment}` → patient. Payment is the payment child row name |
| `/api/method/gupta_dental.api.catalog.get_catalog` | `{}` → `{treatments,medicines,clinic}` |
| `/api/method/gupta_dental.api.catalog.save_treatment` | `{treatment_name,category?,default_rate?,disabled?}` → treatment |
| `/api/method/gupta_dental.api.catalog.add_medicine` | `{item_name}` → `{name,item_name,standard_rate}` |
| `/api/method/gupta_dental.api.dashboard.home` | `{}` → `{patient_count,visit_count,total_billed,total_paid,total_due,followup_count}` |
| `/api/method/gupta_dental.api.dashboard.cash_flow` | `{from_date?,to_date?}` → `{from_date,to_date,total_collected,daily:[{date,amount}],by_mode:{mode:amount}}` |
| `/api/method/gupta_dental.api.drive.status` | `{}` → `{configured,connected,account,folder,error,settings,running,last,history}` |
| `/api/method/gupta_dental.api.drive.connect_start` | `{}` → `{url}` |
| `/api/method/gupta_dental.api.drive.settings_save` | `{on,frequency,time,keep,photos}` → settings. Use `daily` or `weekly`, site-local `HH:MM`, and keep 1–30. Weekly runs on Sunday. Label `photos` “Include site files” |
| `/api/method/gupta_dental.api.drive.backup_now` | `{format:"zip"}` → `{backup}` run ID. Poll status for completion |
| `/api/method/gupta_dental.api.drive.list_backups` | `{}` → `{history}` |
| `/api/method/gupta_dental.api.drive.download_backup` | `{backup}` → `{url}` for the encrypted `.zip.gpg` |
| `/api/method/gupta_dental.api.drive.disconnect` | `{}` → `{ok:true}` |
| `/api/method/gupta_dental.api.drive.callback` | Browser callback. Google supplies `state`, `code` or `error` |
| `/api/method/gupta_dental.api.staff.list_users` | `{search?,start?,limit?}` → `{roles,users}`. Users contain `name,email,first_name,last_name,full_name,mobile_no,enabled` |
| `/api/method/gupta_dental.api.staff.get_user` | `{name}` → user with `roles` and `editable` |
| `/api/method/gupta_dental.api.staff.save_user` | `{email,first_name,roles,last_name?,mobile_no?,enabled?,password?}` → user with roles. Send the password only on create |
| `/api/method/gupta_dental.api.excel.template` | `{}` → `{filename,mime_type,file_base64}` |
| `/api/method/gupta_dental.api.excel.export_patients` | `{}` → `{filename,mime_type,file_base64}` |
| `/api/method/gupta_dental.api.excel.import_patients` | `{file_base64,dry_run}` → `{dry_run,rows,valid,created,skipped:[{row,reason}],errors:[{row,reason}]}` |

## ERPNext setup for the operator

- In Desk, assign Dental Clinic Owner to the person who manages staff. Assign Dental Clinic Doctor to consulting users and Dental Clinic Staff to other clinic users. Each of these roles permits mobile login. Existing Dental Clinic User accounts keep their daily workflow and need an explicit new role for restricted features.
- Pair the clinic WhatsApp account in OpenWA and confirm the session is ready. As System Manager, open **Dental OpenWA Settings** in ERPNext Desk. Enter the gateway origin without `/api`, the session ID, and the API key. Set each staff User's Mobile No with its country code. After successful OTP tests, turn on **Require WhatsApp OTP for Mobile Login** if every new mobile login needs an OTP. This setting does not revoke existing tokens.
- Enable Google Drive API in the Google Cloud project. In Google Settings on `clinic`, enter the OAuth web client ID and secret. Register the exact public HTTPS origin plus `/api/method/gupta_dental.api.drive.callback` as an authorized redirect URI. Set the same origin as `host_name`.
- For a dedicated clinic site, set `dental_drive_allow_site_backup` to true and set `dental_drive_archive_passphrase` to a strong secret of at least 24 characters. Store the passphrase separately so an authorized operator can restore a backup. The encrypted archive contains the site database and site config, plus site files if enabled. A long queue worker is required for uploads, and scheduled backups also require the scheduler.
