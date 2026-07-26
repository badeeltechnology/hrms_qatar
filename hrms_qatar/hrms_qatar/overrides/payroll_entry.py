# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import flt

import erpnext
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_accounting_dimensions


class PayrollEntryQatarMixin:
	"""
	Mixin for Payroll Entry to handle Qatar-specific payroll accounting:
	1. Department/designation-based account selection
	2. Accrual reversal entries with employee party tagging
	"""

	def make_accrual_jv_entry(self, submitted_salary_slips):
		"""
		Override of make_accrual_jv_entry to handle:
		- Department/designation-based account selection
		- Accrual reversal entries with employee party tagging
		"""
		self.check_permission("write")
		employee_wise_accounting_enabled = frappe.db.get_single_value(
			"Payroll Settings", "process_payroll_accounting_entry_based_on_employee"
		)

		# Get salary components with employee details
		salary_components = self._get_salary_components_with_employee_details(submitted_salary_slips)

		if not salary_components:
			return

		# Get employee details map
		employees = list(set(item["employee"] for item in salary_components))
		employee_details_map = self._get_employee_details_map(employees)

		# Separate entries by type
		# Regular entries: (account, cost_center, component_type) -> amount
		regular_earning_entries = {}
		regular_deduction_entries = {}
		accrual_reversal_entries = []  # List of {employee, account, amount, cost_center, component_type}
		advance_deduction_entries = []  # List of {employee, account, amount, cost_center, reference_type, reference_name}
		employee_payable_amounts = {}  # employee -> {earnings, deductions}

		for item in salary_components:
			employee = item["employee"]
			emp_details = employee_details_map.get(employee, {})
			department = emp_details.get("department")
			designation = emp_details.get("designation")

			# Get account with conditions
			account, is_accrual_reversal = self._get_salary_component_account_with_conditions(
				item["salary_component"], employee, department, designation
			)

			if not account:
				frappe.throw(
					_("Please set account in Salary Component {0} for company {1}").format(
						item["salary_component"], self.company
					)
				)

			# Get cost center for employee
			cost_center = self._get_cost_center_for_employee(employee, item.get("salary_structure"))
			amount = flt(item["amount"])
			component_type = item["parentfield"]  # "earnings" or "deductions"

			# Check if this deduction is linked to an Employee Advance
			employee_advance = self._get_advance_deduction(component_type, item)

			if employee_advance:
				# Track advance deductions separately so JE rows get proper references
				advance_deduction_entries.append({
					"employee": employee,
					"account": account,
					"amount": amount,
					"cost_center": cost_center,
					"reference_type": "Employee Advance",
					"reference_name": employee_advance,
				})
			elif is_accrual_reversal:
				# Track separately for employee-wise processing with party
				accrual_reversal_entries.append({
					"employee": employee,
					"account": account,
					"amount": amount,
					"cost_center": cost_center,
					"component_type": component_type,
				})
			else:
				# Aggregate by account and cost_center, but separate earnings from deductions
				key = (account, cost_center)
				if component_type == "earnings":
					regular_earning_entries[key] = regular_earning_entries.get(key, 0) + amount
				else:
					regular_deduction_entries[key] = regular_deduction_entries.get(key, 0) + amount

			# Track employee payable amounts (always, for proper payable calculation)
			if employee not in employee_payable_amounts:
				employee_payable_amounts[employee] = {"earnings": 0, "deductions": 0}

			if component_type == "earnings":
				employee_payable_amounts[employee]["earnings"] += amount
			else:
				employee_payable_amounts[employee]["deductions"] += amount

		# Build journal entry accounts
		precision = frappe.get_precision("Journal Entry Account", "debit_in_account_currency")
		company_currency = erpnext.get_company_currency(self.company)
		accounting_dimensions = get_accounting_dimensions() or []
		accounts = []
		currencies = []
		payable_amount = 0

		# Add regular earning entries (DEBIT - expense)
		for (account, cost_center), amount in regular_earning_entries.items():
			if amount > 0:
				payable_amount = self._add_accounting_entry(
					accounts, account, cost_center, amount,
					currencies, company_currency, payable_amount,
					accounting_dimensions, precision, "debit"
				)

		# Add regular deduction entries (CREDIT - reduces payable)
		for (account, cost_center), amount in regular_deduction_entries.items():
			if amount > 0:
				payable_amount = self._add_accounting_entry(
					accounts, account, cost_center, amount,
					currencies, company_currency, payable_amount,
					accounting_dimensions, precision, "credit"
				)

		# Add accrual reversal entries (with employee party)
		for entry in accrual_reversal_entries:
			if entry["amount"] > 0:
				entry_type = "debit" if entry["component_type"] == "earnings" else "credit"
				payable_amount = self._add_accounting_entry(
					accounts, entry["account"], entry["cost_center"], entry["amount"],
					currencies, company_currency, payable_amount,
					accounting_dimensions, precision, entry_type,
					party=entry["employee"]
				)

		# Add advance deduction entries (with Employee Advance reference + is_advance)
		for entry in advance_deduction_entries:
			if entry["amount"] > 0:
				payable_amount = self._add_accounting_entry(
					accounts, entry["account"], entry["cost_center"], entry["amount"],
					currencies, company_currency, payable_amount,
					accounting_dimensions, precision, "credit",
					party=entry["employee"],
					reference_type="Employee Advance",
					reference_name=entry["reference_name"],
					is_advance="Yes",
				)

		# Add payroll payable entries
		if employee_wise_accounting_enabled:
			for employee, amounts in employee_payable_amounts.items():
				emp_payable = amounts["earnings"] - amounts["deductions"]
				if emp_payable:
					self._add_accounting_entry(
						accounts, self.payroll_payable_account, self.cost_center, emp_payable,
						currencies, company_currency, 0,
						accounting_dimensions, precision, "payable",
						party=employee
					)
		else:
			if payable_amount:
				self._add_accounting_entry(
					accounts, self.payroll_payable_account, self.cost_center, payable_amount,
					currencies, company_currency, 0,
					accounting_dimensions, precision, "payable"
				)

		# Create journal entry
		if accounts:
			# Determine if party is required (for accrual reversal entries)
			has_party_entries = bool(accrual_reversal_entries) or bool(advance_deduction_entries) or employee_wise_accounting_enabled

			submit_jv = not getattr(self, "_skip_jv_submit", False)
			self.make_journal_entry(
				accounts,
				currencies,
				self.payroll_payable_account,
				voucher_type="Journal Entry",
				user_remark=_("Accrual Journal Entry for salaries from {0} to {1}").format(
					self.start_date, self.end_date
				),
				submit_journal_entry=submit_jv,
				submitted_salary_slips=submitted_salary_slips,
				employee_wise_accounting_enabled=has_party_entries,
			)

	def _get_advance_deduction(self, component_type, item):
		"""Check if a deduction is linked to an Employee Advance via Additional Salary."""
		if component_type == "deductions" and item.get("additional_salary"):
			ref_doctype, ref_docname = frappe.db.get_value(
				"Additional Salary",
				item["additional_salary"],
				["ref_doctype", "ref_docname"],
			)
			if ref_doctype == "Employee Advance":
				return ref_docname
		return None

	def _get_salary_component_account_with_conditions(
		self, salary_component, employee=None, department=None, designation=None
	):
		"""
		Get salary component account based on department/designation conditions.
		Falls back through hierarchy: dept+desig → dept → desig → company only
		Within each level, uses priority (lower = higher priority).

		Also returns whether this is an accrual reversal account.
		"""
		filters = {"parent": salary_component, "company": self.company}

		# Try to find the most specific match, ordered by priority
		account = None
		is_accrual_reversal = False

		if department and designation:
			# Try department + designation (most specific)
			result = frappe.db.get_value(
				"Salary Component Account",
				{**filters, "custom_department": department, "custom_designation": designation},
				["account", "custom_is_accrual_reversal", "custom_priority"],
				as_dict=True,
				order_by="custom_priority asc",
			)
			if result:
				account = result.account
				is_accrual_reversal = result.custom_is_accrual_reversal

		if not account and department:
			# Try department only
			result = frappe.db.get_value(
				"Salary Component Account",
				{**filters, "custom_department": department, "custom_designation": ["in", ["", None]]},
				["account", "custom_is_accrual_reversal", "custom_priority"],
				as_dict=True,
				order_by="custom_priority asc",
			)
			if result:
				account = result.account
				is_accrual_reversal = result.custom_is_accrual_reversal

		if not account and designation:
			# Try designation only
			result = frappe.db.get_value(
				"Salary Component Account",
				{**filters, "custom_designation": designation, "custom_department": ["in", ["", None]]},
				["account", "custom_is_accrual_reversal", "custom_priority"],
				as_dict=True,
				order_by="custom_priority asc",
			)
			if result:
				account = result.account
				is_accrual_reversal = result.custom_is_accrual_reversal

		if not account:
			# Fallback to company only (no department/designation filter)
			result = frappe.db.get_value(
				"Salary Component Account",
				{**filters, "custom_department": ["in", ["", None]], "custom_designation": ["in", ["", None]]},
				["account", "custom_is_accrual_reversal", "custom_priority"],
				as_dict=True,
				order_by="custom_priority asc",
			)
			if result:
				account = result.account
				is_accrual_reversal = result.custom_is_accrual_reversal

		if not account:
			# Final fallback - any account for this component/company (for backward compatibility)
			result = frappe.db.get_value(
				"Salary Component Account",
				filters,
				["account", "custom_is_accrual_reversal"],
				as_dict=True,
				order_by="custom_priority asc",
			)
			if result:
				account = result.account
				is_accrual_reversal = result.custom_is_accrual_reversal

		return account, is_accrual_reversal

	def _get_employee_details_map(self, employees):
		"""Get department and designation for a list of employees."""
		if not employees:
			return {}

		employee_details = frappe.get_all(
			"Employee",
			filters={"name": ["in", employees]},
			fields=["name", "department", "designation"],
		)

		return {emp.name: emp for emp in employee_details}

	def _get_salary_components_with_employee_details(self, salary_slips):
		"""Get salary components with employee details from submitted salary slips."""
		if not salary_slips:
			return []

		ss = frappe.qb.DocType("Salary Slip")
		ssd = frappe.qb.DocType("Salary Detail")

		salary_components = (
			frappe.qb.from_(ss)
			.join(ssd)
			.on(ss.name == ssd.parent)
			.select(
				ssd.salary_component,
				ssd.amount,
				ssd.parentfield,
				ssd.additional_salary,
				ss.salary_structure,
				ss.employee,
			)
			.where(
				(ss.name.isin([d.name for d in salary_slips]))
				& (
					(ssd.do_not_include_in_total == 0)
					| ((ssd.do_not_include_in_total == 1) & (ssd.do_not_include_in_accounts == 0))
				)
			)
		).run(as_dict=True)

		return salary_components

	def _get_cost_center_for_employee(self, employee, salary_structure):
		"""Get cost center for an employee."""
		# Try from Salary Structure Assignment
		if salary_structure:
			SalaryStructureAssignment = frappe.qb.DocType("Salary Structure Assignment")
			EmployeeCostCenter = frappe.qb.DocType("Employee Cost Center")

			assignment_subquery = (
				frappe.qb.from_(SalaryStructureAssignment)
				.select(SalaryStructureAssignment.name)
				.where(
					(SalaryStructureAssignment.employee == employee)
					& (SalaryStructureAssignment.salary_structure == salary_structure)
					& (SalaryStructureAssignment.docstatus == 1)
					& (SalaryStructureAssignment.from_date <= self.end_date)
				)
				.orderby(SalaryStructureAssignment.from_date, order=frappe.qb.desc)
				.limit(1)
			)

			cost_centers = dict(
				(
					frappe.qb.from_(EmployeeCostCenter)
					.select(EmployeeCostCenter.cost_center, EmployeeCostCenter.percentage)
					.where(EmployeeCostCenter.parent == assignment_subquery)
				).run(as_list=True)
			)

			if cost_centers:
				# Return the primary cost center (highest percentage or first)
				return max(cost_centers.keys(), key=lambda x: cost_centers[x])

		# Fallback to employee or department cost center
		default_cost_center, department = frappe.get_cached_value(
			"Employee", employee, ["payroll_cost_center", "department"]
		)

		if not default_cost_center and department:
			default_cost_center = frappe.get_cached_value("Department", department, "payroll_cost_center")

		return default_cost_center or self.cost_center

	def _add_accounting_entry(
		self, accounts, account, cost_center, amount,
		currencies, company_currency, payable_amount,
		accounting_dimensions, precision, entry_type,
		party=None, reference_type=None, reference_name=None, is_advance=None,
	):
		"""Add an accounting entry to the accounts list."""
		exchange_rate, amt = self.get_amount_and_exchange_rate_for_journal_entry(
			account, amount, company_currency, currencies
		)

		row = {
			"account": account,
			"exchange_rate": flt(exchange_rate),
			"cost_center": cost_center,
			"project": self.project,
		}

		if entry_type == "debit":
			payable_amount += flt(amount, precision)
			row["debit_in_account_currency"] = flt(amt, precision)
		elif entry_type == "credit":
			payable_amount -= flt(amount, precision)
			row["credit_in_account_currency"] = flt(amt, precision)
		else:  # payable
			row["credit_in_account_currency"] = flt(amt, precision)
			row["reference_type"] = self.doctype
			row["reference_name"] = self.name

		if party:
			row["party_type"] = "Employee"
			row["party"] = party

		if reference_type and reference_name:
			row["reference_type"] = reference_type
			row["reference_name"] = reference_name

		if is_advance:
			row["is_advance"] = is_advance

		# Add accounting dimensions
		for dimension in accounting_dimensions:
			if self.get(dimension):
				row[dimension] = self.get(dimension)

		if amt:
			accounts.append(row)

		return payable_amount

	@frappe.whitelist()
	def create_accrual_jv_for_submitted_slips(self):
		"""Create accrual Journal Entry for salary slips that were manually submitted."""
		self.check_permission("write")

		submitted_slips = frappe.get_all(
			"Salary Slip",
			filters={"payroll_entry": self.name, "docstatus": 1},
			fields=["name"],
		)

		if not submitted_slips:
			frappe.throw(_("No submitted salary slips found for this Payroll Entry."))

		# Check if accrual JV already exists
		je = frappe.qb.DocType("Journal Entry")
		jea = frappe.qb.DocType("Journal Entry Account")

		existing_jv = (
			frappe.qb.from_(je)
			.inner_join(jea)
			.on(je.name == jea.parent)
			.select(je.name)
			.where(
				(je.voucher_type == "Journal Entry")
				& (jea.reference_name == self.name)
				& (jea.reference_type == "Payroll Entry")
				& (je.docstatus.isin([0, 1]))
			)
			.limit(1)
		).run()

		if existing_jv:
			frappe.throw(_("Accrual Journal Entry {0} already exists for this Payroll Entry.").format(existing_jv[0][0]))

		self._skip_jv_submit = True
		self.make_accrual_jv_entry(submitted_slips)
		self.db_set({"salary_slips_submitted": 1, "status": "Submitted"})

	@frappe.whitelist()
	def has_bank_entries(self) -> dict[str, bool]:
		"""Override to show Make Bank Entry button until full payable amount is paid."""
		je = frappe.qb.DocType("Journal Entry")
		jea = frappe.qb.DocType("Journal Entry Account")

		bank_entries = (
			frappe.qb.from_(je)
			.inner_join(jea)
			.on(je.name == jea.parent)
			.select(je.name)
			.where(
				((je.voucher_type == "Bank Entry") | (je.voucher_type == "Cash Entry"))
				& (jea.reference_name == self.name)
				& (jea.reference_type == "Payroll Entry")
				& (je.docstatus == 1)
			)
		).run(as_dict=True)

		all_paid = False
		if bank_entries:
			all_paid = self._is_fully_paid()

		return {
			"has_bank_entries": all_paid,
			"has_bank_entries_for_withheld_salaries": not any(
				employee.is_salary_withheld for employee in self.employees
			),
		}

	def _is_fully_paid(self) -> bool:
		"""Check if the total payable amount has been fully paid via bank/cash entries."""
		from frappe.query_builder.functions import Sum

		je = frappe.qb.DocType("Journal Entry")
		jea = frappe.qb.DocType("Journal Entry Account")

		total_paid = (
			frappe.qb.from_(je)
			.inner_join(jea)
			.on(je.name == jea.parent)
			.select(Sum(jea.debit_in_account_currency))
			.where(
				((je.voucher_type == "Bank Entry") | (je.voucher_type == "Cash Entry"))
				& (jea.reference_name == self.name)
				& (jea.reference_type == "Payroll Entry")
				& (je.docstatus == 1)
			)
		).run()[0][0] or 0

		total_payable = (
			frappe.qb.from_(jea)
			.inner_join(je)
			.on(je.name == jea.parent)
			.select(Sum(jea.credit_in_account_currency))
			.where(
				(je.voucher_type == "Journal Entry")
				& (jea.reference_name == self.name)
				& (jea.reference_type == "Payroll Entry")
				& (jea.account == self.payroll_payable_account)
				& (je.docstatus == 1)
			)
		).run()[0][0] or 0

		return flt(total_paid) >= flt(total_payable)
