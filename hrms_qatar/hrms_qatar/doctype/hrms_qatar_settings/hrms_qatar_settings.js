// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("HRMS Qatar Settings", {
	setup(frm) {
		frm.trigger("set_employee_field_options");
		frm.trigger("set_report_field_options");
	},

	refresh(frm) {
		frm.trigger("set_employee_field_options");
		frm.trigger("set_report_field_options");
	},

	set_employee_field_options(frm) {
		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.hrms_qatar_settings.hrms_qatar_settings.get_employee_date_fields",
			callback(r) {
				if (!r?.message) return;
				const options = r.message.map((f) => f.fieldname).join("\n");
				frm.fields_dict.document_expiry_checks.grid.update_docfield_property("employee_field", "options", options);
				frm.refresh_field("document_expiry_checks");
			},
		});
	},

	set_report_field_options(frm) {
		// Get date fields for expiry
		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.hrms_qatar_settings.hrms_qatar_settings.get_employee_date_fields",
			callback(r) {
				if (!r?.message) return;
				const options = r.message.map((f) => f.fieldname).join("\n");
				frm.fields_dict.document_validity_report_items.grid.update_docfield_property("expiry_field", "options", options);
				frm.refresh_field("document_validity_report_items");
			},
		});

		// Get text fields for document numbers
		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.hrms_qatar_settings.hrms_qatar_settings.get_employee_text_fields",
			callback(r) {
				if (!r?.message) return;
				const options = ["", ...r.message.map((f) => f.fieldname)].join("\n");
				frm.fields_dict.document_validity_report_items.grid.update_docfield_property("document_field", "options", options);
				frm.refresh_field("document_validity_report_items");
			},
		});
	},
});
