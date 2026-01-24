// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("HRMS Qatar Settings", {
	setup: function (frm) {
		frm.trigger("set_employee_field_options");
	},

	refresh: function (frm) {
		frm.trigger("set_employee_field_options");
	},

	set_employee_field_options: function (frm) {
		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.hrms_qatar_settings.hrms_qatar_settings.get_employee_date_fields",
			callback: function (r) {
				if (r && r.message) {
					const options = r.message.map(f => `${f.fieldname}`).join("\n");
					frm.fields_dict.document_expiry_checks.grid.update_docfield_property(
						"employee_field",
						"options",
						options
					);
					frm.refresh_field("document_expiry_checks");
				}
			},
		});
	},
});
