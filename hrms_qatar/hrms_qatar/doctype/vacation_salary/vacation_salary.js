// Copyright (c) 2026, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vacation Salary", {
	refresh(frm) {
		// Set query for vacation_request - only show approved requests for selected employee
		frm.set_query("vacation_request", function() {
			return {
				filters: {
					employee: frm.doc.employee,
					docstatus: 1,
					status: "Approved"
				}
			};
		});

		// Set query for expense_account
		frm.set_query("expense_account", function() {
			return {
				filters: {
					company: frm.doc.company,
					is_group: 0,
					root_type: "Expense"
				}
			};
		});

		// Set query for payable_account
		frm.set_query("payable_account", function() {
			return {
				filters: {
					company: frm.doc.company,
					is_group: 0,
					root_type: "Liability"
				}
			};
		});

		// Set query for cost_center
		frm.set_query("cost_center", function() {
			return {
				filters: {
					company: frm.doc.company,
					is_group: 0
				}
			};
		});

		// Add Calculate button
		if (frm.doc.docstatus === 0 && frm.doc.employee) {
			frm.add_custom_button(__("Calculate"), function() {
				frm.call("calculate_vacation_salary").then(() => {
					frm.refresh_fields();
				});
			});
		}
	},

	employee(frm) {
		// Clear vacation_request when employee changes
		frm.set_value("vacation_request", null);

		if (frm.doc.employee && frm.doc.calculation_date) {
			frm.trigger("calculate");
		}
	},

	calculation_date(frm) {
		if (frm.doc.employee && frm.doc.calculation_date) {
			frm.trigger("calculate");
		}
	},

	calculate(frm) {
		if (frm.doc.docstatus === 0) {
			frm.call("calculate_vacation_salary").then(() => {
				frm.refresh_fields();
			});
		}
	},

	per_day_rate(frm) {
		// Recalculate amount when rate is manually changed
		if (frm.doc.vacation_days_entitled && frm.doc.per_day_rate) {
			let precision = frappe.meta.get_field_precision(
				frappe.meta.get_docfield("Vacation Salary", "vacation_salary_amount"),
				frm.doc
			);
			frm.set_value(
				"vacation_salary_amount",
				flt(flt(frm.doc.vacation_days_entitled) * flt(frm.doc.per_day_rate), precision)
			);
		}
	},

	pay_via_payment_entry(frm) {
		// Clear fields when switching payment mode
		if (frm.doc.pay_via_payment_entry) {
			frm.set_value("payroll_date", null);
		} else {
			frm.set_value("expense_account", null);
			frm.set_value("payable_account", null);
			frm.set_value("cost_center", null);
		}
	}
});
