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
		if not self.currency:
			self.currency = frappe.db.get_value("Company", self.company, "default_currency")
		self.calculation_date = self.calculation_date or getdate()
		self.validate_payroll_date()
		self.calculate_vacation_salary()
		self.warn_duplicate_vacation_salary()
		self.set_status()

	def validate_payroll_date(self):
		"""Validate payroll_date is set when paying via Additional Salary."""
		if not cint(self.pay_via_payment_entry) and not self.payroll_date:
			frappe.throw(_("Payroll Date is mandatory when paying via Additional Salary"))

	def warn_duplicate_vacation_salary(self):
		"""Show warning about existing vacation salary records for the same period."""
		if not self.employee or not self.calculation_start_date or not self.calculation_date:
			return

		# Check for existing submitted vacation salary with same calculation_start_date
		# This is informational only since partial encashment is allowed
		existing_records = frappe.db.get_all(
			"Vacation Salary",
			filters={
				"employee": self.employee,
				"calculation_start_date": self.calculation_start_date,
				"docstatus": 1,
				"name": ["!=", self.name or ""],
			},
			fields=["name", "days_to_encash", "vacation_salary_amount"]
		)

		if existing_records:
			total_encashed = sum(flt(r.days_to_encash) for r in existing_records)
			record_names = ", ".join([r.name for r in existing_records])
			frappe.msgprint(
				_("Note: {0} day(s) already encashed for this service period via: {1}. "
				  "Remaining days available: {2}").format(
					flt(total_encashed, 1),
					frappe.bold(record_names),
					flt(self.remaining_days, 1)
				),
				indicator="blue",
				alert=True
			)
			return

		# Check for overlapping periods with different start dates
		overlapping = frappe.db.sql(
			"""
			SELECT name, calculation_start_date, calculation_date
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND docstatus = 1
				AND name != %s
				AND calculation_start_date != %s
				AND calculation_start_date < %s
				AND calculation_date > %s
			LIMIT 1
			""",
			(self.employee, self.name or "", self.calculation_start_date,
			 self.calculation_date, self.calculation_start_date),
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

	def before_save(self):
		if self.amended_from and self.docstatus == 0:
			self.paid_amount = 0

	def before_submit(self):
		if not self.vacation_salary_amount or self.vacation_salary_amount <= 0:
			frappe.throw(_("Cannot submit with zero or negative vacation salary amount"))

		self.validate_encashment_days()
		self.validate_overlapping_periods()

	def validate_encashment_days(self):
		"""Validate days_to_encash doesn't exceed remaining days."""
		if not self.days_to_encash or flt(self.days_to_encash) <= 0:
			frappe.throw(_("Days to Encash must be greater than zero"))

		# Recalculate encashment details before validation
		self.set_encashment_details()

		if flt(self.days_to_encash) > flt(self.remaining_days):
			frappe.throw(
				_("Days to Encash ({0}) cannot exceed Remaining Days ({1}). "
				  "Days Already Encashed: {2}, Total Entitlement: {3}").format(
					flt(self.days_to_encash, 1),
					flt(self.remaining_days, 1),
					flt(self.days_already_encashed, 1),
					flt(self.vacation_days_entitled, 1)
				),
				title=_("Exceeds Available Days")
			)

	def validate_overlapping_periods(self):
		"""
		Validate vacation salary periods.

		Rules:
		1. Multiple partial encashments with same calculation_start_date are allowed
		2. Overlapping periods with different start dates are not allowed
		"""
		if not self.employee or not self.calculation_start_date or not self.calculation_date:
			return

		# Check for overlapping periods with DIFFERENT calculation_start_date
		# This prevents issues like: Period A (Jan-Jun) and Period B (Mar-Sep)
		overlapping = frappe.db.sql(
			"""
			SELECT name, calculation_start_date, calculation_date
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND docstatus = 1
				AND name != %s
				AND calculation_start_date != %s
				AND calculation_start_date < %s
				AND calculation_date > %s
			LIMIT 1
			""",
			(self.employee, self.name, self.calculation_start_date,
			 self.calculation_date, self.calculation_start_date),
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

	def on_submit(self):
		if self.pay_via_payment_entry:
			self.create_gl_entries()
		else:
			self.create_additional_salary()

	def on_cancel(self):
		if self.pay_via_payment_entry:
			self.validate_no_submitted_journal_entry()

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

	def validate_no_submitted_journal_entry(self):
		"""Block cancellation if a submitted payment Journal Entry exists."""
		je = frappe.db.get_value(
			"Journal Entry",
			{"cheque_no": self.name, "docstatus": 1},
			"name",
		)
		if je:
			frappe.throw(
				_("Cannot cancel because payment Journal Entry {0} is still submitted. "
				  "Please cancel it first.").format(frappe.bold(je))
			)

	@frappe.whitelist()
	def calculate_vacation_salary(self):
		"""Calculate vacation salary based on settings."""
		self.set_calculation_start_date()
		self.set_service_details()
		self.set_total_service_years()

		settings = frappe.get_single("HRMS Qatar Settings")
		if settings.vacation_days_based_on == "Vacation Request Leave Days" and self.vacation_request:
			self.set_entitlement_from_vacation_request(settings)
		else:
			self.set_entitlement_from_rules()

		self.set_encashment_details()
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
		from hrms_qatar.hrms_qatar.utils.vacation_salary import get_vacation_salary_rule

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

	def set_entitlement_from_vacation_request(self, settings):
		"""Get vacation days from linked Vacation Request's leave details,
		filtered by leave_deduction_leave_types in settings."""
		deduction_leave_types = [r.leave_type for r in settings.leave_deduction_leave_types]
		if not deduction_leave_types:
			frappe.throw(
				_("Please configure Leave Types for Deduction in HRMS Qatar Settings "
				  "when using 'Vacation Request Leave Days' method.")
			)

		leave_details = frappe.get_all(
			"Vacation Leave Detail",
			filters={"parent": self.vacation_request, "leave_type": ["in", deduction_leave_types]},
			fields=["leave_type", "days"],
		)

		total_days = sum(flt(r.days) for r in leave_details)
		leave_types_used = ", ".join(r.leave_type for r in leave_details)

		self.vacation_days_entitled = flt(total_days, 1)
		self.matched_rule = "Vacation Request"
		self.annual_entitlement = 0
		self.calculation_formula = f"From {self.vacation_request}: {leave_types_used} = {self.vacation_days_entitled} days"

	def set_encashment_details(self):
		"""Calculate days already encashed and remaining days."""
		if not self.employee or not self.calculation_start_date:
			self.days_already_encashed = 0
			self.remaining_days = flt(self.vacation_days_entitled, 1)
			return

		# Get days already encashed from previous submitted vacation salary records
		# with same calculation_start_date (same service period)
		already_encashed = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(days_to_encash), 0) as total_encashed
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND calculation_start_date = %s
				AND docstatus = 1
				AND name != %s
			""",
			(self.employee, self.calculation_start_date, self.name or ""),
			as_dict=True
		)

		self.days_already_encashed = flt(already_encashed[0].total_encashed if already_encashed else 0, 1)
		self.remaining_days = flt(flt(self.vacation_days_entitled) - flt(self.days_already_encashed), 1)

		# Default days_to_encash to remaining days if not set or if greater than remaining
		if not self.days_to_encash or flt(self.days_to_encash) > flt(self.remaining_days):
			self.days_to_encash = self.remaining_days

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
			from hrms_qatar.hrms_qatar.utils.vacation_salary import evaluate_encashment_formula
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
		"""Calculate total vacation salary amount based on days_to_encash."""
		# Use days_to_encash for partial encashment support
		days_for_calculation = flt(self.days_to_encash) or flt(self.vacation_days_entitled)
		self.vacation_salary_amount = flt(
			flt(days_for_calculation) * flt(self.per_day_rate),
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
		additional_salary.payroll_date = self.payroll_date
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
		"""Get GL entry list for vacation salary.

		Accounting:
		- Debit: Accrual Account (clear the accrued liability)
		- Credit: Payable Account (create payment obligation)

		The expense was already booked during periodic accrual,
		so we only clear the accrual here.
		"""
		gl_entry = []

		# Payable entry (Credit)
		gl_entry.append(
			self.get_gl_dict(
				{
					"account": self.payable_account,
					"credit": self.vacation_salary_amount,
					"credit_in_account_currency": self.vacation_salary_amount,
					"against": self.accrual_account,
					"party_type": "Employee",
					"party": self.employee,
					"against_voucher_type": self.doctype,
					"against_voucher": self.name,
					"cost_center": self.cost_center,
				},
				item=self,
			)
		)

		# Accrual entry (Debit) - Clear the accrued liability
		gl_entry.append(
			self.get_gl_dict(
				{
					"account": self.accrual_account,
					"debit": self.vacation_salary_amount,
					"debit_in_account_currency": self.vacation_salary_amount,
					"against": self.payable_account,
					"party_type": "Employee",
					"party": self.employee,
					"cost_center": self.cost_center,
				},
				item=self,
			)
		)

		return gl_entry


@frappe.whitelist()
def make_journal_entry(vacation_salary):
	"""Create a Journal Entry for Vacation Salary payment."""
	doc = frappe.get_doc("Vacation Salary", vacation_salary)

	if doc.docstatus != 1:
		frappe.throw(_("Vacation Salary must be submitted"))

	outstanding = flt(doc.vacation_salary_amount) - flt(doc.paid_amount)
	if outstanding <= 0:
		frappe.throw(_("No outstanding amount to pay"))

	default_bank = frappe.db.get_value(
		"Company", doc.company, "default_bank_account"
	)

	je = frappe.new_doc("Journal Entry")
	je.company = doc.company
	je.posting_date = frappe.utils.nowdate()
	je.cheque_no = doc.name
	je.cheque_date = frappe.utils.nowdate()
	je.user_remark = _("Payment against Vacation Salary {0} for {1}").format(
		doc.name, doc.employee_name
	)

	# Debit: Payable Account (clear the liability)
	je.append("accounts", {
		"account": doc.payable_account,
		"party_type": "Employee",
		"party": doc.employee,
		"debit_in_account_currency": flt(outstanding, 2),
		"cost_center": doc.cost_center,
	})

	# Credit: Bank/Cash Account
	je.append("accounts", {
		"account": default_bank,
		"credit_in_account_currency": flt(outstanding, 2),
		"cost_center": doc.cost_center,
	})

	je.flags.ignore_permissions = True
	je.insert()

	return je.as_dict()
