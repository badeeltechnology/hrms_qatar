// Copyright (c) 2026, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Bulk Advance Settlement", {
	setup(frm) {
		frm.set_query("salary_component", function () {
			return {
				filters: {
					type: "Deduction",
				},
			};
		});

		frm.set_query("department", function () {
			return {
				filters: {
					company: frm.doc.company,
				},
			};
		});
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Get Advances"), function () {
				if (!frm.doc.company) {
					frappe.throw(__("Please select a Company first"));
					return;
				}
				frm.call("get_open_advances").then(() => {
					frm.refresh_fields();
					frm.dirty();
				});
			});
		}
	},
});
