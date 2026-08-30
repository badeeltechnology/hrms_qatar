// Copyright (c) 2026, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Approval Flow", {
	refresh(frm) {
		frm.trigger("show_employee_count");
	},

	show_employee_count(frm) {
		if (frm.is_new()) return;

		frappe.call({
			method: "frappe.client.get_count",
			args: {
				doctype: "Employee",
				filters: { approval_flow: frm.doc.name, status: "Active" },
			},
			callback(r) {
				if (r && r.message) {
					frm.dashboard.add_indicator(
						__("{0} Active Employees", [r.message]),
						"blue"
					);
				}
			},
		});
	},
});
