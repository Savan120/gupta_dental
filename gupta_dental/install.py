import frappe

ROLE = "Dental Clinic User"
MANAGER_ROLE = "Dental Clinic Manager"
OWNER_ROLE = "Dental Clinic Owner"
DOCTOR_ROLE = "Dental Clinic Doctor"
STAFF_ROLE = "Dental Clinic Staff"
CLINIC_ROLES = (OWNER_ROLE, DOCTOR_ROLE, STAFF_ROLE)
REPORT_ROLES = (OWNER_ROLE, DOCTOR_ROLE)
TREATMENTS = (
    "Consultation", "Dental Examination", "Dental X-Ray", "Scaling", "Polishing",
    "Fluoride Treatment", "Fissure Sealant", "Composite Filling", "Temporary Filling",
    "Glass Ionomer Filling", "Simple Extraction", "Surgical Extraction",
    "Wisdom Tooth Extraction", "Root Canal Treatment", "Root Canal Retreatment",
    "Pulpotomy", "Pulpectomy", "Dental Crown", "Dental Bridge", "Veneer",
    "Complete Denture", "Partial Denture", "Denture Repair", "Dental Implant",
    "Implant Crown", "Teeth Whitening", "Night Guard", "Orthodontic Consultation",
    "Braces Adjustment", "Gum Treatment",
)


def before_install():
    ensure_roles()


def ensure_roles():
    for role in (ROLE, MANAGER_ROLE, *CLINIC_ROLES):
        if not frappe.db.exists("Role", role):
            frappe.get_doc(doctype="Role", role_name=role, desk_access=1).insert(ignore_permissions=True)


def after_migrate():
    if not frappe.db.get_default("dental_approval_start"):
        frappe.db.set_default("dental_approval_start", frappe.utils.now())
    ensure_roles()
    missing = {"created_by_name": ["is", "not set"]}
    owners = frappe.get_all("Dental Patient", filters=missing, pluck="owner", distinct=True)
    if not owners:
        return
    names = dict(frappe.get_all("User", filters={"name": ["in", owners]},
                                fields=["name", "full_name"], as_list=True))
    for owner in owners:
        if owner:
            frappe.db.set_value("Dental Patient", {**missing, "owner": owner}, "created_by_name",
                                names.get(owner) or owner, update_modified=False)


def after_install():
    if not frappe.db.get_default("dental_approval_start"):
        frappe.db.set_default("dental_approval_start", frappe.utils.now())
    from gupta_dental.patches.standard_medicines import execute

    if not frappe.db.exists("Item Group", "Medicine"):
        root = frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ""})
        frappe.get_doc(
            doctype="Item Group", item_group_name="Medicine", parent_item_group=root
        ).insert()
    execute()
    for name in TREATMENTS:
        if not frappe.db.exists("Dental Treatment", name):
            frappe.get_doc(
                doctype="Dental Treatment", treatment_name=name, default_rate=0
            ).insert()
