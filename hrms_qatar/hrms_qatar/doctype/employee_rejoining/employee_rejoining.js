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

		if (actual <= expected) {
			frm.set_value("rejoining_status", "On Time");
			frm.set_value("days_late", 0);
		} else {
			frm.set_value("rejoining_status", "Late");
			const days_late = frappe.datetime.get_diff(frm.doc.actual_rejoining_date, frm.doc.expected_rejoining_date);
			frm.set_value("days_late", days_late);
		}
	},
});
