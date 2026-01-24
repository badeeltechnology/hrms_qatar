# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, date_diff, flt, getdate

from hrms.hr.doctype.leave_application.leave_application import (
	get_leave_balance_on,
	get_leave_details,
	get_number_of_leave_days,
)
from hrms.hr.utils import validate_active_employee, set_employee_name


class VacationRequest(Document):
	def validate(self):
		validate_active_employee(self.employee)
		set_employee_name(self)
		self.validate_dates()
		self.validate_leave_details()
		self.calculate_total_days()
		self.validate_date_continuity()
		self.update_leave_balances()
		self.set_expected_rejoining_date()
		self.set_last_rejoining_date()

	def set_expected_rejoining_date(self):
		"""Set expected rejoining date as to_date + 1"""
		if self.to_date:
			self.expected_rejoining_date = add_days(self.to_date, 1)

	def set_last_rejoining_date(self):
		"""Fetch last rejoining date from Employee Rejoining or opening balance"""
		from hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining import (
			get_last_rejoining_date,
		)
		self.last_rejoining_date = get_last_rejoining_date(self.employee)

	def on_submit(self):
		if self.status in ["Open", "Cancelled"]:
			frappe.throw(_("Only Vacation Requests with status 'Approved' and 'Rejected' can be submitted"))

		# Only create leave applications if approved
		if self.status == "Approved":
			self.create_leave_applications()

	def before_cancel(self):
		self.status = "Cancelled"

	def on_cancel(self):
		self.cancel_leave_applications()

	def validate_dates(self):
		if self.from_date and self.to_date and getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("To Date cannot be before From Date"))

	def validate_leave_details(self):
		if not self.leave_details:
			frappe.throw(_("Please add at least one leave type in Leave Details"))

		for row in self.leave_details:
			if getdate(row.to_date) < getdate(row.from_date):
				frappe.throw(
					_("Row {0}: To Date cannot be before From Date").format(row.idx)
				)
			# Validate dates are within vacation period
			if getdate(row.from_date) < getdate(self.from_date) or getdate(row.to_date) > getdate(self.to_date):
				frappe.throw(
					_("Row {0}: Leave dates must be within the vacation period ({1} to {2})").format(
						row.idx, self.from_date, self.to_date
					)
				)

	def validate_date_continuity(self):
		"""Validate that leave details cover the entire vacation period without gaps or overlaps"""
		if not self.leave_details:
			return

		# Sort leave details by from_date
		sorted_details = sorted(self.leave_details, key=lambda x: getdate(x.from_date))

		# Check first row starts at vacation from_date
		if getdate(sorted_details[0].from_date) != getdate(self.from_date):
			frappe.throw(
				_("Leave breakdown must start from {0}").format(self.from_date)
			)

		# Check last row ends at vacation to_date
		if getdate(sorted_details[-1].to_date) != getdate(self.to_date):
			frappe.throw(
				_("Leave breakdown must end at {0}").format(self.to_date)
			)

		# Check continuity (no gaps or overlaps)
		for i in range(1, len(sorted_details)):
			prev_to_date = getdate(sorted_details[i - 1].to_date)
			curr_from_date = getdate(sorted_details[i].from_date)
			expected_from_date = add_days(prev_to_date, 1)

			if curr_from_date != expected_from_date:
				frappe.throw(
					_("Row {0}: From Date should be {1} to maintain continuity with previous row").format(
						sorted_details[i].idx, expected_from_date
					)
				)

	def calculate_total_days(self):
		"""Calculate total vacation days and days for each leave detail row"""
		total_days = 0
		for row in self.leave_details:
			days = get_number_of_leave_days(
				self.employee,
				row.leave_type,
				row.from_date,
				row.to_date,
				half_day=0,
				half_day_date=None,
			)
			row.days = days
			total_days += days

		self.total_days = total_days

	def update_leave_balances(self):
		"""Update leave balance for each row"""
		for row in self.leave_details:
			balance = get_leave_balance_on(
				self.employee,
				row.leave_type,
				row.from_date,
				to_date=row.to_date,
			)
			row.leave_balance = flt(balance)

	def create_leave_applications(self):
		"""Create Leave Applications for each leave detail row"""
		for row in self.leave_details:
			leave_application = frappe.new_doc("Leave Application")
			leave_application.employee = self.employee
			leave_application.leave_type = row.leave_type
			leave_application.from_date = row.from_date
			leave_application.to_date = row.to_date
			leave_application.description = self.description
			leave_application.leave_approver = self.leave_approver
			leave_application.status = "Approved"
			leave_application.posting_date = self.posting_date
			leave_application.follow_via_email = 0
			leave_application.flags.ignore_permissions = True
			leave_application.insert()
			leave_application.submit()

			# Update the row with created leave application
			row.db_set("leave_application", leave_application.name)

		frappe.msgprint(
			_("Created {0} Leave Application(s)").format(len(self.leave_details)),
			alert=True,
			indicator="green",
		)

	def cancel_leave_applications(self):
		"""Cancel all linked Leave Applications"""
		for row in self.leave_details:
			if row.leave_application:
				leave_application = frappe.get_doc("Leave Application", row.leave_application)
				if leave_application.docstatus == 1:
					leave_application.flags.ignore_permissions = True
					leave_application.cancel()

		frappe.msgprint(
			_("Cancelled {0} Leave Application(s)").format(len(self.leave_details)),
			alert=True,
			indicator="orange",
		)


@frappe.whitelist()
def get_employee_leave_balance(employee, date=None):
	"""Get leave balance details for an employee"""
	if not date:
		date = frappe.utils.nowdate()

	leave_details = get_leave_details(employee, date)
	return leave_details


@frappe.whitelist()
def calculate_leave_days(employee, leave_type, from_date, to_date):
	"""Calculate number of leave days for given date range"""
	days = get_number_of_leave_days(
		employee,
		leave_type,
		from_date,
		to_date,
		half_day=0,
		half_day_date=None,
	)
	balance = get_leave_balance_on(employee, leave_type, from_date, to_date=to_date)
	return {"days": days, "balance": balance}


@frappe.whitelist()
def get_document_expiry_status(employee, to_date):
	"""
	Fetch document expiry status for an employee based on HRMS Qatar Settings.
	Returns list of documents with their expiry status.
	"""
	if not employee or not to_date:
		return []

	to_date = getdate(to_date)
	today = getdate(frappe.utils.nowdate())

	# Get settings
	settings = frappe.get_single("HRMS Qatar Settings")
	if not settings.document_expiry_checks:
		return []

	# Get employee data
	employee_doc = frappe.get_doc("Employee", employee)

	document_status = []
	for check in settings.document_expiry_checks:
		expiry_date = employee_doc.get(check.employee_field)

		if not expiry_date:
			# Field has no value
			document_status.append({
				"document_name": check.label,
				"expiry_date": None,
				"status": "Valid",
				"remarks": "No expiry date set"
			})
			continue

		expiry_date = getdate(expiry_date)
		alert_days = check.alert_days_before or 0

		# Calculate status
		if expiry_date < today:
			status = "Expired"
			remarks = "Already expired"
		elif expiry_date <= to_date:
			status = "Expiring Soon"
			days_diff = date_diff(expiry_date, today)
			remarks = f"Expires in {days_diff} days (during vacation)"
		elif alert_days > 0 and expiry_date <= add_days(to_date, alert_days):
			status = "Expiring Soon"
			days_diff = date_diff(expiry_date, today)
			remarks = f"Expires in {days_diff} days (within alert period)"
		else:
			status = "Valid"
			remarks = ""

		document_status.append({
			"document_name": check.label,
			"expiry_date": expiry_date,
			"status": status,
			"remarks": remarks
		})

	return document_status
