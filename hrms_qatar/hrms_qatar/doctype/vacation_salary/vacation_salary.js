// Copyright (c) 2026, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vacation Salary", {
	refresh(frm) {
		// Auto-set currency from company if missing
		if (frm.doc.company && !frm.doc.currency) {
			frappe.db.get_value("Company", frm.doc.company, "default_currency", (r) => {
				if (r && r.default_currency) {
					frm.set_value("currency", r.default_currency);
				}
			});
		}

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

		// Set query for accrual_account (liability account for clearing accrual)
		frm.set_query("accrual_account", function() {
			return {
				filters: {
					company: frm.doc.company,
					is_group: 0,
					root_type: "Liability"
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

		// Add Calculate button for draft documents
		if (frm.doc.docstatus === 0 && frm.doc.employee) {
			frm.add_custom_button(__("Calculate"), function() {
				frm.call("calculate_vacation_salary").then(() => {
					frm.refresh_fields();
				});
			});
		}

		// Add Create Journal Entry button for submitted documents with pay_via_payment_entry
		if (frm.doc.docstatus === 1 && frm.doc.pay_via_payment_entry) {
			if (frm.doc.status === "Unpaid" || flt(frm.doc.paid_amount) < flt(frm.doc.vacation_salary_amount)) {
				frm.add_custom_button(__("Create Journal Entry"), function() {
					frm.trigger("make_journal_entry");
				}, __("Create"));
			}
		}
	},

	make_journal_entry(frm) {
		return frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.vacation_salary.vacation_salary.make_journal_entry",
			args: {
				vacation_salary: frm.doc.name,
			},
			callback: function(r) {
				if (r.message) {
					var doc = frappe.model.sync(r.message);
					frappe.set_route("Form", doc[0].doctype, doc[0].name);
				}
			}
		});
	},

	employee(frm) {
		// Clear vacation_request when employee changes
		frm.set_value("vacation_request", null);

		if (frm.doc.employee) {
			if (frm.doc.company && !frm.doc.currency) {
				frappe.db.get_value("Company", frm.doc.company, "default_currency", (r) => {
					if (r && r.default_currency) {
						frm.set_value("currency", r.default_currency);
					}
				});
			}

			if (frm.doc.calculation_date) {
				frm.trigger("calculate");
			}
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
		frm.trigger("recalculate_amount");
	},

	days_to_encash(frm) {
		// Validate days_to_encash doesn't exceed remaining days
		if (frm.doc.days_to_encash && frm.doc.remaining_days) {
			if (flt(frm.doc.days_to_encash) > flt(frm.doc.remaining_days)) {
				frappe.msgprint({
					title: __("Warning"),
					indicator: "orange",
					message: __("Days to Encash ({0}) exceeds Remaining Days ({1})", [
						flt(frm.doc.days_to_encash, 1),
						flt(frm.doc.remaining_days, 1)
					])
				});
			}
		}
		frm.trigger("recalculate_amount");
	},

	recalculate_amount(frm) {
		// Recalculate amount based on days_to_encash
		const days = flt(frm.doc.days_to_encash) || flt(frm.doc.vacation_days_entitled);
		if (days && frm.doc.per_day_rate) {
			let precision = frappe.meta.get_field_precision(
				frappe.meta.get_docfield("Vacation Salary", "vacation_salary_amount"),
				frm.doc
			);
			frm.set_value(
				"vacation_salary_amount",
				flt(flt(days) * flt(frm.doc.per_day_rate), precision)
			);
		}
	},

	pay_via_payment_entry(frm) {
		// Clear fields when switching payment mode
		if (frm.doc.pay_via_payment_entry) {
			frm.set_value("payroll_date", null);
		} else {
			frm.set_value("accrual_account", null);
			frm.set_value("payable_account", null);
			frm.set_value("cost_center", null);
		}
	}
});
