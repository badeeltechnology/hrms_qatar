// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Employee Rejoining", {
	setup(frm) {
		frm.set_query("employee", erpnext.queries.employee);

		frm.set_query("vacation_request", () => ({
			query: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_vacation_requests_without_rejoining",
			filters: { employee: frm.doc.employee || undefined },
		}));

		frm.set_query("leave_type_for_late_days", () => ({
			filters: { docstatus: 0 },
		}));
	},

	refresh(frm) {
		if (frm.doc.rejoining_status === "Late" && frm.doc.days_late > 0) {
			frm.dashboard.set_headline_alert(
				`<strong style="color: orange;">${__("Employee rejoined {0} day(s) late", [frm.doc.days_late])}</strong>`
			);
		}

		if (frm.doc.rejoining_status === "Early" && frm.doc.days_early > 0) {
			frm.dashboard.set_headline_alert(
				`<strong style="color: blue;">${__("Employee rejoined {0} day(s) early", [frm.doc.days_early])}</strong>`
			);
		}

		if (frm.doc.docstatus === 0 && frm.fields_dict.early_return_adjustments) {
			frm.fields_dict.early_return_adjustments.grid.update_docfield_property("adjustment_days", "read_only", 0);
		}
	},

	vacation_request(frm) {
		if (!frm.doc.vacation_request) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_vacation_details",
			args: { vacation_request: frm.doc.vacation_request },
			callback(r) {
				if (r?.message) {
					frm.set_value("employee", r.message.employee);
					frm.set_value("expected_rejoining_date", r.message.expected_rejoining_date);
				}
			},
		});
	},

	actual_rejoining_date(frm) {
		if (!frm.doc.vacation_request || !frm.doc.actual_rejoining_date) {
			frm.trigger("calculate_status");
			return;
		}

		frappe.db.get_value("Vacation Request", frm.doc.vacation_request, "from_date", (r) => {
			if (r?.from_date && frm.doc.actual_rejoining_date <= r.from_date) {
				frappe.msgprint({
					title: __("Invalid Date"),
					message: __("Actual Rejoining Date must be after vacation start date ({0})", [
						frappe.datetime.str_to_user(r.from_date),
					]),
					indicator: "red",
				});
				frm.set_value("actual_rejoining_date", null);
				return;
			}
			frm.trigger("calculate_status");
		});
	},

	expected_rejoining_date(frm) {
		frm.trigger("calculate_status");
	},

	calculate_status(frm) {
		if (!frm.doc.expected_rejoining_date || !frm.doc.actual_rejoining_date) return;

		const expected = frappe.datetime.str_to_obj(frm.doc.expected_rejoining_date);
		const actual = frappe.datetime.str_to_obj(frm.doc.actual_rejoining_date);

		frm.set_value("days_late", 0);
		frm.set_value("days_early", 0);

		if (actual < expected) {
			frm.set_value("rejoining_status", "Early");
			frm.set_value("days_early", frappe.datetime.get_diff(frm.doc.expected_rejoining_date, frm.doc.actual_rejoining_date));
			frm.trigger("populate_early_return_adjustments");
		} else if (actual > expected) {
			frm.set_value("rejoining_status", "Late");
			frm.set_value("days_late", frappe.datetime.get_diff(frm.doc.actual_rejoining_date, frm.doc.expected_rejoining_date));
			frm.clear_table("early_return_adjustments");
			frm.refresh_field("early_return_adjustments");
		} else {
			frm.set_value("rejoining_status", "On Time");
			frm.clear_table("early_return_adjustments");
			frm.refresh_field("early_return_adjustments");
		}
	},

	populate_early_return_adjustments(frm) {
		if (!frm.doc.vacation_request || !frm.doc.actual_rejoining_date) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_early_return_adjustments",
			args: {
				vacation_request: frm.doc.vacation_request,
				actual_rejoining_date: frm.doc.actual_rejoining_date,
			},
			callback(r) {
				if (!r?.message?.length) return;

				frm.clear_table("early_return_adjustments");
				let total_early_days = 0;

				r.message.forEach((adj) => {
					let row = frm.add_child("early_return_adjustments");
					Object.assign(row, {
						leave_type: adj.leave_type,
						is_lwp: adj.is_lwp,
						leave_application: adj.leave_application,
						unused_from_date: adj.unused_from_date,
						unused_to_date: adj.unused_to_date,
						suggested_days: adj.suggested_days,
						adjustment_days: adj.adjustment_days,
					});
					total_early_days += adj.suggested_days;
				});

				frm.set_value("days_early", total_early_days);
				frm.refresh_field("early_return_adjustments");
				frappe.show_alert({ message: __("Early return adjustments populated"), indicator: "blue" });
			},
		});
	},
});

frappe.ui.form.on("Early Return Leave Adjustment", {
	form_render(frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		if (!row.is_lwp && frm.doc.docstatus === 0) {
			frm.fields_dict.early_return_adjustments.grid.grid_rows_by_docname[cdn].toggle_editable("adjustment_days", true);
		}
	},
});
