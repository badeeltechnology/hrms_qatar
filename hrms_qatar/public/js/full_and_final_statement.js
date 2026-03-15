// Copyright (c) 2026, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Full and Final Statement", {
	refresh: function (frm) {
		// Extend the set_queries to include Vacation Salary filters
		frm.events.set_vacation_salary_query(frm);
	},

	set_vacation_salary_query: function (frm) {
		// Override reference_document query for payables to handle Vacation Salary
		frm.set_query("reference_document", "payables", function (doc, cdt, cdn) {
			let fnf_doc = frappe.get_doc(cdt, cdn);
			let filters = {};

			frappe.model.with_doctype(fnf_doc.reference_document_type, function () {
				if (frappe.model.is_tree(fnf_doc.reference_document_type)) {
					filters["is_group"] = 0;
				}

				if (frappe.model.is_submittable(fnf_doc.reference_document_type)) {
					filters["docstatus"] = ["!=", 2];
				}

				if (frappe.meta.has_field(fnf_doc.reference_document_type, "company")) {
					filters["company"] = frm.doc.company;
				}

				if (frappe.meta.has_field(fnf_doc.reference_document_type, "employee")) {
					filters["employee"] = frm.doc.employee;
				}

				// Handle Leave Encashment
				if (fnf_doc.reference_document_type === "Leave Encashment") {
					filters["status"] = "Unpaid";
					filters["pay_via_payment_entry"] = 1;
				}

				// Handle Vacation Salary - only show unpaid records with pay_via_payment_entry
				if (fnf_doc.reference_document_type === "Vacation Salary") {
					filters["status"] = ["in", ["Unpaid", "Partially Paid"]];
					filters["pay_via_payment_entry"] = 1;
					filters["docstatus"] = 1;
				}
			});

			return {
				filters: filters,
			};
		});
	},
});

// Override the reference_document change handler to use our custom get_account_and_amount
frappe.ui.form.on("Full and Final Outstanding Statement", {
	reference_document: function (frm, cdt, cdn) {
		const child = locals[cdt][cdn];
		if (child.reference_document_type && child.reference_document) {
			frappe.call({
				method: "hrms_qatar.hrms_qatar.overrides.full_and_final_statement.get_account_and_amount",
				args: {
					ref_doctype: child.reference_document_type,
					ref_document: child.reference_document,
					company: frm.doc.company,
				},
				callback: function (r) {
					if (r.message) {
						frappe.model.set_value(cdt, cdn, "account", r.message[0]);
						frappe.model.set_value(cdt, cdn, "amount", r.message[1]);
					}
				},
			});
		}
	},
});
