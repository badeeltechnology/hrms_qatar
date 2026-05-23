frappe.ui.form.on("Payroll Entry", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;

		// Show "Create Accrual Journal Entry" button when salary slips are submitted
		// but accrual JV was not created (e.g. slips submitted manually)
		if (
			!frm.doc.salary_slips_submitted &&
			frm.doc.__onload &&
			frm.doc.__onload.submitted_ss
		) {
			frm.add_custom_button(__("Create Accrual Journal Entry"), function () {
				frm.call({
					method: "create_accrual_jv_for_submitted_slips",
					doc: frm.doc,
					callback: function () {
						frm.reload_doc();
					},
				});
			}).addClass("btn-primary");
		}
	},
});
