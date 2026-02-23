# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe


def update_vacation_salary_status(doc, method=None):
	"""
	Update Vacation Salary status when Salary Slip is submitted/cancelled.
	Called via doc_events hook on Salary Slip.
	"""
	additional_salary_docs = frappe.db.get_all(
		"Additional Salary",
		filters={
			"payroll_date": ("between", [doc.start_date, doc.end_date]),
			"employee": doc.employee,
			"ref_doctype": "Vacation Salary",
			"docstatus": 1,
		},
		fields=["ref_docname", "name"],
	)

	if not additional_salary_docs:
		return

	status = "Paid" if doc.docstatus == 1 else "Unpaid"
	earnings = {entry.additional_salary for entry in doc.earnings}

	for additional_salary in additional_salary_docs:
		if additional_salary.name in earnings:
			frappe.db.set_value(
				"Vacation Salary", additional_salary.ref_docname, "status", status
			)
