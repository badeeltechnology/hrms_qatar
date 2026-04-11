# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class BulkAdvanceSettlement(Document):
	def validate(self):
		self.remove_zero_deduction_rows()
		self.validate_deduction_amounts()

	def remove_zero_deduction_rows(self):
		"""Remove rows where deduction amount is zero."""
		self.advances = [row for row in self.advances if flt(row.deduction_amount) > 0]

	def validate_deduction_amounts(self):
		if not self.advances:
			frappe.throw(_("Please set Deduction Amount for at least one advance"))

		for row in self.advances:
			balance = flt(row.pending_amount)
			if flt(row.deduction_amount) > balance:
				frappe.throw(
					_("Row {0}: Deduction Amount ({1}) cannot exceed balance amount ({2}) for {3}").format(
						row.idx,
						frappe.format_value(row.deduction_amount, {"fieldtype": "Currency"}),
						frappe.format_value(balance, {"fieldtype": "Currency"}),
						row.employee_advance,
					)
				)

	def on_submit(self):
		self.create_additional_salaries()

	def on_cancel(self):
		self.cancel_additional_salaries()

	def create_additional_salaries(self):
		for row in self.advances:
			additional_salary = frappe.new_doc("Additional Salary")
			additional_salary.employee = row.employee
			additional_salary.company = self.company
			additional_salary.salary_component = self.salary_component
			additional_salary.payroll_date = self.payroll_date
			additional_salary.amount = row.deduction_amount
			additional_salary.currency = frappe.db.get_value("Company", self.company, "default_currency")
			additional_salary.overwrite_salary_structure_amount = 0
			additional_salary.ref_doctype = "Employee Advance"
			additional_salary.ref_docname = row.employee_advance
			additional_salary.flags.ignore_permissions = True
			additional_salary.insert()
			additional_salary.submit()

			row.db_set("additional_salary", additional_salary.name)

		frappe.msgprint(
			_("Created {0} Additional Salary entries").format(len(self.advances)),
			alert=True,
			indicator="green",
		)

	def cancel_additional_salaries(self):
		for row in self.advances:
			if row.additional_salary:
				doc = frappe.get_doc("Additional Salary", row.additional_salary)
				if doc.docstatus == 1:
					doc.flags.ignore_permissions = True
					doc.cancel()
				row.db_set("additional_salary", "")

	@frappe.whitelist()
	def get_open_advances(self):
		"""Fetch all open Employee Advances (Paid status with repay_unclaimed_amount_from_salary)
		that don't already have an Additional Salary deduction for the same payroll period."""
		if not self.company:
			frappe.throw(_("Please select a Company first"))

		# Get Employee Advances that are Paid and have repay_unclaimed_amount_from_salary checked
		conditions = "ea.company = %(company)s"
		values = {"company": self.company}

		if getattr(self, "department", None):
			conditions += " AND ea.department = %(department)s"
			values["department"] = self.department

		if getattr(self, "branch", None):
			conditions += " AND emp.branch = %(branch)s"
			values["branch"] = self.branch

		advances = frappe.db.sql(
			"""
			SELECT
				ea.name as employee_advance,
				ea.employee,
				ea.employee_name,
				ea.department,
				ea.posting_date,
				ea.advance_amount,
				ea.paid_amount,
				ea.claimed_amount,
				ea.return_amount
			FROM `tabEmployee Advance` ea
			INNER JOIN `tabEmployee` emp ON emp.name = ea.employee
			WHERE {conditions}
				AND ea.docstatus = 1
				AND ea.status = 'Paid'
				AND ea.repay_unclaimed_amount_from_salary = 1
				AND (ea.advance_amount - ea.claimed_amount - ea.return_amount) > 0
			ORDER BY ea.employee, ea.posting_date
			""".format(conditions=conditions),
			values,
			as_dict=True,
		)

		if not advances:
			frappe.msgprint(_("No open Employee Advances found for {0}").format(self.company))
			return

		# Filter out advances that already have an unprocessed Additional Salary deduction
		self.advances = []
		for adv in advances:
			# Check if there's already an Additional Salary for this advance
			existing = frappe.db.exists(
				"Additional Salary",
				{
					"ref_doctype": "Employee Advance",
					"ref_docname": adv.employee_advance,
					"docstatus": 1,
				},
			)
			if existing:
				continue

			balance = flt(adv.advance_amount) - flt(adv.claimed_amount) - flt(adv.return_amount)

			self.append(
				"advances",
				{
					"employee": adv.employee,
					"employee_name": adv.employee_name,
					"department": adv.department,
					"employee_advance": adv.employee_advance,
					"posting_date": adv.posting_date,
					"advance_amount": adv.advance_amount,
					"paid_amount": adv.paid_amount,
					"pending_amount": balance,
					"deduction_amount": 0,
				},
			)

		if not self.advances:
			frappe.msgprint(_("All open advances already have Additional Salary deductions"))
