// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("HRMS Qatar Settings", {
	setup(frm) {
		frm.trigger("set_employee_field_options");
		frm.trigger("set_report_field_options");
	},

	refresh(frm) {
		frm.add_custom_button(__("Record Past Air Tickets"), () => {
			frappe.confirm(
				__("Create booked Air Tickets for every approved Vacation Request marked 'Air Ticket: Provided' or 'One Way' that has no ticket yet? Booking details and cost stay blank."),
				() =>
					frappe.call({
						method: "hrms_qatar.hrms_qatar.utils.air_ticket.record_past_tickets",
						freeze: true,
						freeze_message: __("Recording past tickets..."),
						callback({ message: r }) {
							if (!r) return;
							frappe.msgprint(
								__("{0} past tickets recorded, {1} already recorded or skipped (out of {2} vacation requests).", [
									r.created,
									r.skipped,
									r.found,
								])
							);
						},
					})
			);
		}, __("Air Ticket"));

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
