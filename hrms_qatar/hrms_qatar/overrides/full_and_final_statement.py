# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt


class FullAndFinalStatementQatarMixin:
	"""Mixin to add Vacation Salary support to Full and Final Statement."""

	def get_payable_component(self):
		"""Override to include Vacation Salary in payables."""
		components = [
			"Gratuity",
			"Expense Claim",
			"Bonus",
			"Leave Encashment",
			"Vacation Salary",  # Added for Qatar HRMS
		]
		return components

	@frappe.whitelist()
	def get_outstanding_statements(self):
		"""Override to fetch Vacation Salary records along with other payables."""
		if not self.relieving_date:
			frappe.throw(
				_("Set Relieving Date for Employee: {0}").format(
					frappe.utils.get_link_to_form("Employee", self.employee)
				)
			)

		if not self.payables:
			self.add_withheld_salary_slips()
			self.add_vacation_salary_records()  # Add vacation salary records
			components = self.get_payable_component()
			# Remove Vacation Salary from generic components since we handle it separately
			components = [c for c in components if c != "Vacation Salary"]
			self.create_component_row(components, "payables")

		if not self.receivables:
			components = self.get_receivable_component()
			self.create_component_row(components, "receivables")

		self.get_assets_statements()

	def add_vacation_salary_records(self):
		"""Add unpaid Vacation Salary records with pay_via_payment_entry to payables."""
		vacation_salaries = frappe.get_all(
			"Vacation Salary",
			filters={
				"employee": self.employee,
				"docstatus": 1,
				"pay_via_payment_entry": 1,
				"status": ["in", ["Unpaid", "Partially Paid"]],
			},
			fields=["name", "vacation_salary_amount", "paid_amount", "payable_account"],
		)

		for vs in vacation_salaries:
			outstanding_amount = flt(vs.vacation_salary_amount) - flt(vs.paid_amount)
			if outstanding_amount > 0:
				self.append(
					"payables",
					{
						"status": "Unsettled",
						"component": "Vacation Salary",
						"reference_document_type": "Vacation Salary",
						"reference_document": vs.name,
						"account": vs.payable_account,
						"amount": outstanding_amount,
					},
				)


def get_vacation_salary_account_and_amount(ref_document, company):
	"""Get account and amount for Vacation Salary reference."""
	details = frappe.db.get_value(
		"Vacation Salary",
		ref_document,
		["payable_account", "vacation_salary_amount", "paid_amount"],
		as_dict=True,
	)

	if not details:
		return None

	payable_account = details.payable_account
	# Return outstanding amount (total - already paid)
	amount = flt(details.vacation_salary_amount) - flt(details.paid_amount)

	# If no payable_account is set, use default from company
	if not payable_account:
		payable_account = frappe.get_cached_value("Company", company, "default_payroll_payable_account")

	return [payable_account, amount]


@frappe.whitelist()
def get_account_and_amount(ref_doctype, ref_document, company):
	"""
	Override of hrms.hr.doctype.full_and_final_statement.full_and_final_statement.get_account_and_amount
	to add Vacation Salary support.
	"""
	if not ref_doctype or not ref_document:
		return None

	# Handle Vacation Salary
	if ref_doctype == "Vacation Salary":
		return get_vacation_salary_account_and_amount(ref_document, company)

	# For all other doctypes, call the original function
	from hrms.hr.doctype.full_and_final_statement.full_and_final_statement import (
		get_account_and_amount as original_get_account_and_amount,
	)

	return original_get_account_and_amount(ref_doctype, ref_document, company)
