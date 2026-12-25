frappe.ui.form.on("Dental Patient", {
    setup(frm) {
        frm.set_query("item", "visit_medicines", () => ({
            filters: { item_group: "Medicine", disabled: 0 },
        }));
    },
});
