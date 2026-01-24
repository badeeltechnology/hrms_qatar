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
from hrms.hr.utils import set_employee_name, validate_active_employee
from hrms.hr.doctype.leave_application.leave_application import (
	get_leave_allocation_records,
	is_lwp,
)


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

	def on_submit(self):
		if self.status in ["Open", "Cancelled"]:
			frappe.throw(_("Only Approved or Rejected Vacation Requests can be submitted"))

		if self.status == "Approved":
			self.validate_leave_balance()
			self.validate_overlapping_applications()
			self.create_leave_applications()

	def before_cancel(self):
		self.status = "Cancelled"

	def on_cancel(self):
		self.cancel_leave_applications()

	def set_expected_rejoining_date(self):
		if self.to_date:
			self.expected_rejoining_date = add_days(self.to_date, 1)

	def set_last_rejoining_date(self):
		from hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining import (
			get_last_rejoining_date,
		)

		self.last_rejoining_date = get_last_rejoining_date(self.employee)

	def validate_dates(self):
		if self.from_date and self.to_date and getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("To Date cannot be before From Date"))

	def validate_leave_details(self):
		if not self.leave_details:
			frappe.throw(_("Please add at least one leave type in Leave Details"))

		for row in self.leave_details:
			if getdate(row.to_date) < getdate(row.from_date):
				frappe.throw(_("Row {0}: To Date cannot be before From Date").format(row.idx))

			if getdate(row.from_date) < getdate(self.from_date) or getdate(row.to_date) > getdate(self.to_date):
				frappe.throw(
					_("Row {0}: Leave dates must be within vacation period ({1} to {2})").format(
						row.idx, self.from_date, self.to_date
					)
				)

	def validate_date_continuity(self):
		if not self.leave_details:
			return

		sorted_details = sorted(self.leave_details, key=lambda x: getdate(x.from_date))

		if getdate(sorted_details[0].from_date) != getdate(self.from_date):
			frappe.throw(_("Leave breakdown must start from {0}").format(self.from_date))

		if getdate(sorted_details[-1].to_date) != getdate(self.to_date):
			frappe.throw(_("Leave breakdown must end at {0}").format(self.to_date))

		for i in range(1, len(sorted_details)):
			prev_to = getdate(sorted_details[i - 1].to_date)
			curr_from = getdate(sorted_details[i].from_date)
			expected = add_days(prev_to, 1)

			if curr_from != expected:
				frappe.throw(
					_("Row {0}: From Date should be {1} to maintain continuity").format(
						sorted_details[i].idx, expected
					)
				)

	def calculate_total_days(self):
		total = 0
		for row in self.leave_details:
			row.days = get_number_of_leave_days(
				self.employee, row.leave_type, row.from_date, row.to_date
			)
			total += row.days
		self.total_days = total

	def update_leave_balances(self):
		for row in self.leave_details:
			row.leave_balance = flt(
				get_leave_balance_on(self.employee, row.leave_type, row.from_date, to_date=row.to_date)
			)

	def validate_leave_balance(self):
		for row in self.leave_details:
			if is_lwp(row.leave_type):
				continue

			balance = get_leave_balance_on(
				self.employee, row.leave_type, row.from_date, to_date=row.to_date
			)
			if flt(row.days) > flt(balance):
				frappe.throw(
					_("Row {0}: Insufficient leave balance for {1}. Available: {2}, Required: {3}").format(
						row.idx, row.leave_type, balance, row.days
					)
				)

	def validate_overlapping_applications(self):
		for row in self.leave_details:
			overlapping = frappe.db.sql(
				"""
				SELECT name, from_date, to_date
				FROM `tabLeave Application`
				WHERE employee = %s
					AND docstatus < 2
					AND status IN ('Open', 'Approved')
					AND (from_date BETWEEN %s AND %s OR to_date BETWEEN %s AND %s
						OR %s BETWEEN from_date AND to_date)
				""",
				(self.employee, row.from_date, row.to_date, row.from_date, row.to_date, row.from_date),
				as_dict=True,
			)

			if overlapping:
				frappe.throw(
					_("Row {0}: Leave Application {1} already exists for overlapping dates").format(
						row.idx, overlapping[0].name
					)
				)

	def create_leave_applications(self):
		for row in self.leave_details:
			leave = frappe.new_doc("Leave Application")
			leave.employee = self.employee
			leave.leave_type = row.leave_type
			leave.from_date = row.from_date
			leave.to_date = row.to_date
			leave.description = self.description
			leave.leave_approver = self.leave_approver
			leave.status = "Approved"
			leave.posting_date = self.posting_date
			leave.follow_via_email = 0
			leave.flags.ignore_permissions = True
			leave.insert()
			leave.save()
			leave.submit()
			row.db_set("leave_application", leave.name)

		frappe.msgprint(
			_("Created {0} Leave Application(s)").format(len(self.leave_details)),
			alert=True,
			indicator="green",
		)

	def cancel_leave_applications(self):
		count = 0
		for row in self.leave_details:
			if row.leave_application:
				doc = frappe.get_doc("Leave Application", row.leave_application)
				if doc.docstatus == 1:
					doc.flags.ignore_permissions = True
					doc.cancel()
					count += 1

		if count:
			frappe.msgprint(
				_("Cancelled {0} Leave Application(s)").format(count), alert=True, indicator="orange"
			)


@frappe.whitelist()
def get_employee_leave_balance(employee, date=None):
	if not date:
		date = frappe.utils.nowdate()
	return get_leave_details(employee, date)


@frappe.whitelist()
def calculate_leave_days(employee, leave_type, from_date, to_date):
	days = get_number_of_leave_days(employee, leave_type, from_date, to_date)
	balance = get_leave_balance_on(employee, leave_type, from_date, to_date=to_date)
	return {"days": days, "balance": balance}


@frappe.whitelist()
def get_document_expiry_status(employee, to_date):
	if not employee or not to_date:
		return []

	to_date = getdate(to_date)
	today = getdate(frappe.utils.nowdate())

	settings = frappe.get_single("HRMS Qatar Settings")
	if not settings.document_expiry_checks:
		return []

	employee_doc = frappe.get_doc("Employee", employee)
	result = []

	for check in settings.document_expiry_checks:
		expiry_date = employee_doc.get(check.employee_field)

		if not expiry_date:
			result.append({
				"document_name": check.label,
				"expiry_date": None,
				"status": "Valid",
				"remarks": "No expiry date set",
			})
			continue

		expiry_date = getdate(expiry_date)
		alert_days = check.alert_days_before or 0

		if expiry_date < today:
			status, remarks = "Expired", "Already expired"
		elif expiry_date <= to_date:
			status = "Expiring Soon"
			remarks = f"Expires in {date_diff(expiry_date, today)} days (during vacation)"
		elif alert_days > 0 and expiry_date <= add_days(to_date, alert_days):
			status = "Expiring Soon"
			remarks = f"Expires in {date_diff(expiry_date, today)} days (within alert period)"
		else:
			status, remarks = "Valid", ""

		result.append({
			"document_name": check.label,
			"expiry_date": expiry_date,
			"status": status,
			"remarks": remarks,
		})

	return result
