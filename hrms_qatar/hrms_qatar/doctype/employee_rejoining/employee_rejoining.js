// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Employee Rejoining", {
	setup: function (frm) {
		frm.set_query("employee", erpnext.queries.employee);

		frm.set_query("vacation_request", function () {
			return {
				filters: {
					docstatus: 1,
					status: "Approved",
					employee: frm.doc.employee || undefined,
				},
			};
		});

		frm.set_query("leave_type_for_late_days", function () {
			return {
				filters: {
					docstatus: 0,
				},
			};
		});
	},

	refresh: function (frm) {
		// Show warning if late
		if (frm.doc.rejoining_status === "Late" && frm.doc.days_late > 0) {
			frm.dashboard.set_headline_alert(
				`<strong style="color: orange;">${__("Employee rejoined {0} day(s) late", [frm.doc.days_late])}</strong>`
			);
		}

		// Show info if early
		if (frm.doc.rejoining_status === "Early" && frm.doc.days_early > 0) {
			frm.dashboard.set_headline_alert(
				`<strong style="color: blue;">${__("Employee rejoined {0} day(s) early", [frm.doc.days_early])}</strong>`
			);
		}

		// Make early_return_adjustments grid editable before submission
		if (frm.doc.docstatus === 0) {
			frm.fields_dict.early_return_adjustments.grid.update_docfield_property(
				"adjustment_days",
				"read_only",
				0
			);
		}
	},

	vacation_request: function (frm) {
		if (frm.doc.vacation_request) {
			frappe.call({
				method: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_vacation_details",
				args: {
					vacation_request: frm.doc.vacation_request,
				},
				callback: function (r) {
					if (r && r.message) {
						frm.set_value("employee", r.message.employee);
						frm.set_value("expected_rejoining_date", r.message.expected_rejoining_date);
					}
				},
			});
		}
	},

	actual_rejoining_date: function (frm) {
		frm.trigger("calculate_status");
	},

	expected_rejoining_date: function (frm) {
		frm.trigger("calculate_status");
	},

	calculate_status: function (frm) {
		if (!frm.doc.expected_rejoining_date || !frm.doc.actual_rejoining_date) {
			return;
		}

		const expected = frappe.datetime.str_to_obj(frm.doc.expected_rejoining_date);
		const actual = frappe.datetime.str_to_obj(frm.doc.actual_rejoining_date);

		// Reset both fields
		frm.set_value("days_late", 0);
		frm.set_value("days_early", 0);

		if (actual < expected) {
			// Early return
			const days_early = frappe.datetime.get_diff(frm.doc.expected_rejoining_date, frm.doc.actual_rejoining_date);
			frm.set_value("rejoining_status", "Early");
			frm.set_value("days_early", days_early);
			// Populate early return adjustments
			frm.trigger("populate_early_return_adjustments");
		} else if (actual > expected) {
			// Late return
			const days_late = frappe.datetime.get_diff(frm.doc.actual_rejoining_date, frm.doc.expected_rejoining_date);
			frm.set_value("rejoining_status", "Late");
			frm.set_value("days_late", days_late);
			// Clear early return adjustments
			frm.clear_table("early_return_adjustments");
			frm.refresh_field("early_return_adjustments");
		} else {
			// On time
			frm.set_value("rejoining_status", "On Time");
			// Clear early return adjustments
			frm.clear_table("early_return_adjustments");
			frm.refresh_field("early_return_adjustments");
		}
	},

	populate_early_return_adjustments: function (frm) {
		if (!frm.doc.vacation_request || !frm.doc.actual_rejoining_date) {
			return;
		}

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_early_return_adjustments",
			args: {
				vacation_request: frm.doc.vacation_request,
				actual_rejoining_date: frm.doc.actual_rejoining_date,
			},
			callback: function (r) {
				if (r && r.message && r.message.length > 0) {
					frm.clear_table("early_return_adjustments");

					r.message.forEach(function (adjustment) {
						let row = frm.add_child("early_return_adjustments");
						row.leave_type = adjustment.leave_type;
						row.is_lwp = adjustment.is_lwp;
						row.leave_application = adjustment.leave_application;
						row.unused_from_date = adjustment.unused_from_date;
						row.unused_to_date = adjustment.unused_to_date;
						row.suggested_days = adjustment.suggested_days;
						row.adjustment_days = adjustment.adjustment_days;
					});

					frm.refresh_field("early_return_adjustments");

					frappe.show_alert({
						message: __("Early return adjustments populated. Please review and adjust days as needed."),
						indicator: "blue",
					});
				}
			},
		});
	},
});

// Child table event handlers
frappe.ui.form.on("Early Return Leave Adjustment", {
	form_render: function (frm, cdt, cdn) {
		// Make adjustment_days editable when row form is opened
		let row = locals[cdt][cdn];
		if (!row.is_lwp && frm.doc.docstatus === 0) {
			frm.fields_dict.early_return_adjustments.grid.grid_rows_by_docname[cdn].toggle_editable("adjustment_days", true);
		}
	},

	early_return_adjustments_add: function (frm, cdt, cdn) {
		// Ensure new rows have editable adjustment_days
		frm.refresh_field("early_return_adjustments");
	},
});
