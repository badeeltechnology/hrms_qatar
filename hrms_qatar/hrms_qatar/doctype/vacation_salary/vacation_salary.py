# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, date_diff

from erpnext.accounts.general_ledger import make_gl_entries
from erpnext.controllers.accounts_controller import AccountsController

from hrms.hr.utils import set_employee_name, validate_active_employee


class VacationSalary(AccountsController):
	def validate(self):
		set_employee_name(self)
		validate_active_employee(self.employee)
		self.calculation_date = self.calculation_date or getdate()
		self.calculate_vacation_salary()
		self.warn_duplicate_vacation_salary()
		self.set_status()

	def warn_duplicate_vacation_salary(self):
		"""Show warning if potential duplicate/overlapping vacation salary exists."""
		if not self.employee or not self.calculation_start_date or not self.calculation_date:
			return

		# Check for existing submitted vacation salary with same calculation_start_date
		existing_same_start = frappe.db.get_value(
			"Vacation Salary",
			{
				"employee": self.employee,
				"calculation_start_date": self.calculation_start_date,
				"docstatus": 1,
				"name": ["!=", self.name],
			},
			"name"
		)

		if existing_same_start:
			frappe.msgprint(
				_("Warning: Vacation Salary {0} already exists for this employee with the same service period start date {1}. "
				  "This document will be blocked on submission.").format(
					frappe.bold(existing_same_start),
					frappe.format(self.calculation_start_date, {"fieldtype": "Date"})
				),
				indicator="orange",
				alert=True
			)
			return

		# Check for overlapping periods
		overlapping = frappe.db.sql(
			"""
			SELECT name, calculation_start_date, calculation_date
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND docstatus = 1
				AND name != %s
				AND calculation_start_date < %s
				AND calculation_date > %s
			LIMIT 1
			""",
			(self.employee, self.name, self.calculation_date, self.calculation_start_date),
			as_dict=True
		)

		if overlapping:
			existing = overlapping[0]
			frappe.msgprint(
				_("Warning: This vacation salary period overlaps with {0} (period: {1} to {2}). "
				  "This document will be blocked on submission.").format(
					frappe.bold(existing.name),
					frappe.format(existing.calculation_start_date, {"fieldtype": "Date"}),
					frappe.format(existing.calculation_date, {"fieldtype": "Date"})
				),
				indicator="orange",
				alert=True
			)
			return

		# Check if there's a more recent vacation salary
		future_vacation_salary = frappe.db.sql(
			"""
			SELECT name, calculation_date
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND docstatus = 1
				AND name != %s
				AND calculation_date >= %s
			ORDER BY calculation_date DESC
			LIMIT 1
			""",
			(self.employee, self.name, self.calculation_start_date),
			as_dict=True
		)

		if future_vacation_salary:
			existing = future_vacation_salary[0]
			frappe.msgprint(
				_("Warning: Employee already has Vacation Salary {0} with calculation date {1}. "
				  "New vacation salary should start after that date. This document will be blocked on submission.").format(
					frappe.bold(existing.name),
					frappe.format(existing.calculation_date, {"fieldtype": "Date"})
				),
				indicator="orange",
				alert=True
			)

	def before_submit(self):
		if not self.vacation_salary_amount or self.vacation_salary_amount <= 0:
			frappe.throw(_("Cannot submit with zero or negative vacation salary amount"))

		self.validate_duplicate_vacation_salary()

	def validate_duplicate_vacation_salary(self):
		"""
		Prevent duplicate vacation salary for the same service period.

		Rules:
		1. Same calculation_start_date = same service period start (duplicate)
		2. Overlapping periods are not allowed
		3. New vacation salary's calculation_start_date should be >= last vacation salary's calculation_date
		"""
		if not self.employee or not self.calculation_start_date or not self.calculation_date:
			return

		# Check for existing submitted vacation salary with same calculation_start_date
		existing_same_start = frappe.db.exists(
			"Vacation Salary",
			{
				"employee": self.employee,
				"calculation_start_date": self.calculation_start_date,
				"docstatus": 1,
				"name": ["!=", self.name],
			}
		)

		if existing_same_start:
			frappe.throw(
				_("Vacation Salary {0} already exists for employee {1} with the same service period start date {2}").format(
					existing_same_start,
					self.employee_name or self.employee,
					frappe.format(self.calculation_start_date, {"fieldtype": "Date"})
				),
				title=_("Duplicate Vacation Salary")
			)

		# Check for overlapping periods
		# Overlap: new_start < existing_end AND new_end > existing_start
		overlapping = frappe.db.sql(
			"""
			SELECT name, calculation_start_date, calculation_date
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND docstatus = 1
				AND name != %s
				AND calculation_start_date < %s
				AND calculation_date > %s
			LIMIT 1
			""",
			(self.employee, self.name, self.calculation_date, self.calculation_start_date),
			as_dict=True
		)

		if overlapping:
			existing = overlapping[0]
			frappe.throw(
				_("Vacation Salary period overlaps with {0} (period: {1} to {2})").format(
					existing.name,
					frappe.format(existing.calculation_start_date, {"fieldtype": "Date"}),
					frappe.format(existing.calculation_date, {"fieldtype": "Date"})
				),
				title=_("Overlapping Vacation Salary Period")
			)

		# Check if there's a more recent vacation salary (calculation_date > this calculation_start_date)
		# This means the employee already has a vacation salary that covers a period after this one starts
		future_vacation_salary = frappe.db.sql(
			"""
			SELECT name, calculation_date
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND docstatus = 1
				AND name != %s
				AND calculation_date >= %s
			ORDER BY calculation_date DESC
			LIMIT 1
			""",
			(self.employee, self.name, self.calculation_start_date),
			as_dict=True
		)

		if future_vacation_salary:
			existing = future_vacation_salary[0]
			frappe.throw(
				_("Cannot create Vacation Salary starting from {0}. Employee already has Vacation Salary {1} with calculation date {2}. "
				  "The new vacation salary period should start after the last vacation salary's calculation date.").format(
					frappe.format(self.calculation_start_date, {"fieldtype": "Date"}),
					existing.name,
					frappe.format(existing.calculation_date, {"fieldtype": "Date"})
				),
				title=_("Invalid Vacation Salary Period")
			)

	def on_submit(self):
		if self.pay_via_payment_entry:
			self.create_gl_entries()
		else:
			self.create_additional_salary()

	def on_cancel(self):
		if self.additional_salary:
			additional_salary_doc = frappe.get_doc("Additional Salary", self.additional_salary)
			if additional_salary_doc.docstatus == 1:
				additional_salary_doc.flags.ignore_permissions = True
				additional_salary_doc.cancel()
			self.db_set("additional_salary", "")

		if self.pay_via_payment_entry:
			self.create_gl_entries(cancel=True)
			self.ignore_linked_doctypes = ["GL Entry", "Payment Ledger Entry", "Advance Payment Ledger Entry"]

		self.set_status(update=True)

	@frappe.whitelist()
	def calculate_vacation_salary(self):
		"""Calculate vacation salary based on service period and rules."""
		self.set_calculation_start_date()
		self.set_service_details()
		self.set_total_service_years()  # For rule matching (from DOJ)
		self.set_entitlement_from_rules()
		self.set_per_day_rate()
		self.set_vacation_salary_amount()

	def set_calculation_start_date(self):
		"""Get start date: last rejoining > opening_last_rejoining_date > DOJ"""
		from hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining import (
			get_last_rejoining_date,
		)

		start_date = get_last_rejoining_date(self.employee)
		if not start_date:
			start_date = frappe.db.get_value("Employee", self.employee, "date_of_joining")

		self.calculation_start_date = start_date

	def set_service_details(self):
		"""Calculate days worked and years of service."""
		if not self.calculation_start_date or not self.calculation_date:
			return

		start = getdate(self.calculation_start_date)
		end = getdate(self.calculation_date)

		if start >= end:
			frappe.throw(_("Calculation start date must be before calculation date"))

		self.days_worked = date_diff(end, start)

		# Get days_in_year from settings (default 365)
		settings = frappe.get_single("HRMS Qatar Settings")
		days_in_year = cint(settings.days_in_year) or 365

		self.days_in_year_used = days_in_year
		self.years_of_service = flt(self.days_worked / days_in_year, 2)

	def set_total_service_years(self):
		"""Calculate total service years from date of joining (for rule matching)."""
		date_of_joining = frappe.db.get_value("Employee", self.employee, "date_of_joining")
		if not date_of_joining or not self.calculation_date:
			self.total_service_years = 0
			return

		doj = getdate(date_of_joining)
		end = getdate(self.calculation_date)

		if doj >= end:
			self.total_service_years = 0
			return

		total_days = date_diff(end, doj)

		# Use same days_in_year setting for consistency
		settings = frappe.get_single("HRMS Qatar Settings")
		days_in_year = cint(settings.days_in_year) or 365

		self.total_service_years = flt(total_days / days_in_year, 2)

	def set_entitlement_from_rules(self):
		"""Match vacation salary rule and set entitlement."""
		# Use total_service_years (from DOJ) for rule matching, not years_of_service (from rejoining)
		rule = get_vacation_salary_rule(self.employee, self.total_service_years)

		if rule:
			self.matched_rule = rule.rule_name
			self.annual_entitlement = rule.annual_vacation_days

			# Get days_in_year from settings (default 365)
			settings = frappe.get_single("HRMS Qatar Settings")
			days_in_year = cint(settings.days_in_year) or 365

			self.vacation_days_entitled = flt(
				(self.days_worked / days_in_year) * rule.annual_vacation_days, 1
			)

			# Store calculation formula for display
			self.calculation_formula = (
				f"({self.days_worked} / {days_in_year}) × {rule.annual_vacation_days} = {self.vacation_days_entitled}"
			)
		else:
			frappe.msgprint(
				_("No matching Vacation Salary Rule found. Please configure rules in HRMS Qatar Settings."),
				alert=True,
				indicator="orange"
			)
			self.matched_rule = None
			self.annual_entitlement = 0
			self.vacation_days_entitled = 0
			self.calculation_formula = None

	def set_per_day_rate(self):
		"""Get per-day rate from Salary Structure."""
		if self.per_day_rate:  # Allow manual override
			return

		from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import (
			get_assigned_salary_structure,
		)

		salary_structure = get_assigned_salary_structure(self.employee, self.calculation_date)
		if not salary_structure:
			frappe.msgprint(_("No Salary Structure assigned"), alert=True, indicator="orange")
			self.per_day_rate = 0
			return

		structure_doc = frappe.get_cached_doc("Salary Structure", salary_structure)

		# Check if formula-based calculation is enabled
		if (
			structure_doc.get("custom_leave_encashment_based_on_formula")
			and structure_doc.get("custom_leave_encashment_formula")
		):
			from hrms_qatar.hrms_qatar.overrides.leave_encashment import evaluate_encashment_formula
			rate = evaluate_encashment_formula(
				self.employee,
				salary_structure,
				self.calculation_date,
				structure_doc.custom_leave_encashment_formula
			)
			self.per_day_rate = flt(rate, self.precision("per_day_rate"))
			return

		# Fallback to fixed rate from assignment or structure
		rate = frappe.db.get_value(
			"Salary Structure Assignment",
			filters={
				"employee": self.employee,
				"salary_structure": salary_structure,
				"docstatus": 1,
				"from_date": ["<=", self.calculation_date],
			},
			fieldname="leave_encashment_amount_per_day",
			order_by="from_date desc",
		)

		if not rate:
			rate = frappe.db.get_value(
				"Salary Structure", salary_structure, "leave_encashment_amount_per_day"
			)

		self.per_day_rate = flt(rate, self.precision("per_day_rate"))

	def set_vacation_salary_amount(self):
		"""Calculate total vacation salary amount."""
		self.vacation_salary_amount = flt(
			flt(self.vacation_days_entitled) * flt(self.per_day_rate),
			self.precision("vacation_salary_amount")
		)

	def set_status(self, update=False):
		"""Set document status based on payment state."""
		precision = self.precision("paid_amount")
		status = None

		if self.docstatus == 0:
			status = "Draft"
		elif self.docstatus == 2:
			status = "Cancelled"
		elif self.docstatus == 1:
			if self.pay_via_payment_entry:
				if flt(self.paid_amount, precision) >= flt(self.vacation_salary_amount, precision):
					status = "Paid"
				else:
					status = "Unpaid"
			else:
				# For Additional Salary mode, check if salary slip is submitted
				if self.is_additional_salary_processed():
					status = "Paid"
				else:
					status = "Unpaid"

		if update:
			self.db_set("status", status)
			self.notify_update()
		else:
			self.status = status

	def is_additional_salary_processed(self):
		"""Check if Additional Salary has been processed in a Salary Slip."""
		if not self.additional_salary:
			return False

		# Check if any submitted salary slip contains this additional salary
		return frappe.db.exists(
			"Salary Detail",
			{
				"parenttype": "Salary Slip",
				"docstatus": 1,
				"additional_salary": self.additional_salary
			}
		)

	def create_additional_salary(self):
		"""Create Additional Salary for payroll processing."""
		settings = frappe.get_single("HRMS Qatar Settings")
		if not settings.vacation_salary_component:
			frappe.throw(_("Please set Vacation Salary Component in HRMS Qatar Settings"))

		additional_salary = frappe.new_doc("Additional Salary")
		additional_salary.company = self.company
		additional_salary.employee = self.employee
		additional_salary.currency = self.currency
		additional_salary.salary_component = settings.vacation_salary_component
		additional_salary.payroll_date = self.payroll_date or self.calculation_date
		additional_salary.amount = self.vacation_salary_amount
		additional_salary.overwrite_salary_structure_amount = 0
		additional_salary.ref_doctype = self.doctype
		additional_salary.ref_docname = self.name
		additional_salary.flags.ignore_permissions = True
		additional_salary.insert()
		additional_salary.submit()

		self.db_set("additional_salary", additional_salary.name)

		frappe.msgprint(
			_("Created Additional Salary {0}").format(additional_salary.name),
			alert=True,
			indicator="green"
		)

	def set_total_advance_paid(self):
		"""Update paid amount from Payment Ledger (called by Payment Entry)."""
		from frappe.query_builder.functions import Abs, Sum

		aple = frappe.qb.DocType("Advance Payment Ledger Entry")
		paid_amount = (
			frappe.qb.from_(aple)
			.select(Abs(Sum(aple.amount)).as_("paid_amount"))
			.where(
				(aple.company == self.company)
				& (aple.against_voucher_type == self.doctype)
				& (aple.against_voucher_no == self.name)
				& (aple.delinked == 0)
			)
		).run(as_dict=True)[0].paid_amount or 0

		if flt(paid_amount) > self.vacation_salary_amount:
			frappe.throw(_("Paid Amount cannot be greater than Vacation Salary Amount"))

		self.db_set("paid_amount", paid_amount)
		self.set_status(update=True)

	def create_gl_entries(self, cancel=False):
		"""Create GL entries for Payment Entry mode."""
		gl_entries = self.get_gl_entries()
		make_gl_entries(gl_entries, cancel)

	def get_gl_entries(self):
		"""Get GL entry list for vacation salary."""
		gl_entry = []

		# Payable entry (Credit)
		gl_entry.append(
			self.get_gl_dict(
				{
					"account": self.payable_account,
					"credit": self.vacation_salary_amount,
					"credit_in_account_currency": self.vacation_salary_amount,
					"against": self.expense_account,
					"party_type": "Employee",
					"party": self.employee,
					"against_voucher_type": self.doctype,
					"against_voucher": self.name,
					"cost_center": self.cost_center,
				},
				item=self,
			)
		)

		# Expense entry (Debit)
		gl_entry.append(
			self.get_gl_dict(
				{
					"account": self.expense_account,
					"debit": self.vacation_salary_amount,
					"debit_in_account_currency": self.vacation_salary_amount,
					"against": self.payable_account,
					"cost_center": self.cost_center,
				},
				item=self,
			)
		)

		return gl_entry


def get_vacation_salary_rule(employee, years_of_service):
	"""
	Get matching vacation salary rule based on service years and department.

	Priority:
	1. Rules with matching department (more specific)
	2. Rules without department (generic)
	3. Within same specificity, use priority field
	"""
	department = frappe.db.get_value("Employee", employee, "department")
	settings = frappe.get_single("HRMS Qatar Settings")

	if not settings.vacation_salary_rules:
		return None

	matching_rules = []
	for rule in settings.vacation_salary_rules:
		# Check minimum service years
		if years_of_service < flt(rule.min_service_years):
			continue

		# Check maximum service years (0 means no limit)
		if rule.max_service_years and years_of_service >= flt(rule.max_service_years):
			continue

		# Check department match
		if rule.department and rule.department != department:
			continue

		# Calculate specificity score
		# Department match gets higher priority (1000 bonus)
		# Lower priority number = higher priority
		specificity = (1000 if rule.department else 0) - (rule.priority or 0)
		matching_rules.append((specificity, rule))

	if matching_rules:
		# Sort by specificity (descending) to get most specific rule first
		matching_rules.sort(key=lambda x: x[0], reverse=True)
		return matching_rules[0][1]

	return None
