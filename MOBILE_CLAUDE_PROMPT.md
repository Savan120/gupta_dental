# Gupta Dental Android: Staff password setup link

On **New Staff User**, add a **Password setup** choice with **Email**, **WhatsApp**, **Both**, and **Set manually**. Keep the email, name, role, and Active fields. Email is required for the ERPNext account with every option. Require a WhatsApp mobile number with country code for **WhatsApp** or **Both**.

Show **First password** only for **Set manually**. Clear it when the owner switches to a link option. Require **Active** for link delivery. Change the submit button to **Create and send setup link** when a link option is selected.

Use the existing owner-only API:

```http
POST /api/method/gupta_dental.api.staff.save_user
Authorization: token API_KEY:API_SECRET
Content-Type: application/json

{
  "email": "staff@example.com",
  "first_name": "Staff",
  "last_name": "Member",
  "mobile_no": "+919876543210",
  "roles": ["Dental Clinic Staff"],
  "enabled": true,
  "setup_link_channel": "both"
}
```

Use `email`, `whatsapp`, or `both` for the link options. Omit `password` for these options. For **Set manually**, send `setup_link_channel: "manual"` and the initial `password`. Keep the existing staff edit form.

When `message.setup_link.status` is `queued`, show **User created. Password setup link queued** and display the selected channel. Queued does not mean delivered. ERPNext emails the link for **Email**, sends it to the saved mobile number for **WhatsApp**, or uses both channels for **Both**. The recipient opens the link in a browser to set their password. The app never receives the generated password or reset link. Keep sign-in and forgot-password flows unchanged.

Deploy the updated local ERPNext code before enabling this option against the live site. ERPNext needs its public HTTPS address, a queue worker, an outgoing email account for email, and a paired OpenWA session for WhatsApp.

## Google Play website and privacy links

Add **Privacy Policy** to the sign-in screen and Settings. Open `https://guptadental.duckdns.org/privacy-policy` in the system browser without requiring app sign-in. Add **Clinic Website** in Settings and link to `https://guptadental.duckdns.org/home`.

Add **Request Account Deletion** to signed-in Settings. Open `https://guptadental.duckdns.org/account-deletion` in the browser. Explain that the clinic verifies and processes the request. Do not label sign-out or deactivation as deletion. Send no account token or patient data in any of these URLs.

Verify the three HTTPS URLs on the production host before publishing an Android build. In Play Console, enter the public Privacy Policy URL and the account-deletion URL where requested. Review Data safety using the released APK and production configuration, including staff accounts, patient health and billing information, WhatsApp, exports, and optional Google Drive backup.
