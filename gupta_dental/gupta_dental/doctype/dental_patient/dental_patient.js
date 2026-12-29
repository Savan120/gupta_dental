frappe.ui.form.on("Dental Patient", {
    refresh(frm) {
        if (frm.is_new() || !frm.doc.visits?.length) return;
        frm.add_custom_button(__("Visit PDF"), () => {
            choose_visit(frm, frm.doc.visits, __("Download"), (visit_no) => {
                const params = new URLSearchParams({
                    doctype: frm.doctype, name: frm.doc.name, format: "Gupta Dental Receipt",
                    no_letterhead: "1", visit_no,
                });
                window.open("/api/method/frappe.utils.print_format.download_pdf?" + params, "_blank", "noopener");
            });
        });
        const assigned = frm.doc.visits.filter(row => row.consulting_doctor === frappe.session.user);
        if (!assigned.length || !frappe.user.has_role("Dental Clinic Doctor")) return;
        frm.add_custom_button(__("Approve Prescription"), () => {
            choose_visit(frm, assigned, __("Approve"), (visit_no) => {
                frappe.confirm(__("Approve the saved prescription and aftercare for this visit? This also permits your configured signature on the PDF."), async () => {
                    await frappe.call({
                        method: "gupta_dental.api.visit.approve_prescription",
                        args: {patient: frm.doc.name, visit_no, modified: frm.doc.modified},
                        freeze: true,
                    });
                    await frm.reload_doc();
                    frappe.show_alert(__("Prescription approved"));
                });
            });
        });
    },
    setup(frm) {
        frm.set_query("item", "visit_medicines", () => ({
            filters: { item_group: "Medicine", disabled: 0 },
        }));
    },
});

function choose_visit(frm, visits, action, callback) {
    if (frm.is_dirty()) return frappe.msgprint(__("Save changes first."));
    const options = visits.map(row => ({
        label: frappe.datetime.str_to_user(row.visit_date) + " · " + frappe.utils.escape_html(row.visit_no),
        value: row.visit_no,
    }));
    frappe.prompt(
        [{fieldname: "visit", fieldtype: "Select", label: __("Visit"), options, reqd: 1}],
        values => callback(values.visit), __("Select visit"), action
    );
}
