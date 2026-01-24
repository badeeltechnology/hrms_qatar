# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, date_diff, getdate


class EmployeeRejoining(Document):
	def validate(self):
		self.set_expected_rejoining_date()
		self.calculate_rejoining_status()

	def on_submit(self):
		if self.rejoining_status == "Late" and self.create_leave_for_late_days:
			self.create_late_leave_application()

	def on_cancel(self):
		self.cancel_leave_application()

	def set_expected_rejoining_date(self):
		"""Set expected rejoining date from vacation request"""
		if self.vacation_request and not self.expected_rejoining_date:
			vacation_to_date = frappe.db.get_value(
				"Vacation Request", self.vacation_request, "to_date"
			)
			if vacation_to_date:
				self.expected_rejoining_date = add_days(vacation_to_date, 1)

	def calculate_rejoining_status(self):
		"""Calculate if employee rejoined on time or late"""
		if not self.expected_rejoining_date or not self.actual_rejoining_date:
			return

		expected = getdate(self.expected_rejoining_date)
		actual = getdate(self.actual_rejoining_date)

		if actual <= expected:
			self.rejoining_status = "On Time"
			self.days_late = 0
		else:
			self.rejoining_status = "Late"
			self.days_late = date_diff(actual, expected)

	def create_late_leave_application(self):
		"""Create leave application for late rejoining days"""
		if not self.leave_type_for_late_days:
			frappe.throw(_("Please select Leave Type for Late Days"))

		if self.days_late <= 0:
			return

		# Calculate leave dates (from expected to day before actual)
		from_date = self.expected_rejoining_date
		to_date = add_days(self.actual_rejoining_date, -1)

		leave_application = frappe.new_doc("Leave Application")
		leave_application.employee = self.employee
		leave_application.leave_type = self.leave_type_for_late_days
		leave_application.from_date = from_date
		leave_application.to_date = to_date
		leave_application.description = f"Late rejoining from vacation ({self.vacation_request})"
		leave_application.status = "Approved"
		leave_application.posting_date = self.posting_date
		leave_application.follow_via_email = 0
		leave_application.flags.ignore_permissions = True
		leave_application.insert()
		leave_application.submit()

		self.db_set("leave_application", leave_application.name)

		frappe.msgprint(
			_("Created Leave Application {0} for {1} late days").format(
				leave_application.name, self.days_late
			),
			alert=True,
			indicator="green",
		)

	def cancel_leave_application(self):
		"""Cancel linked leave application"""
		if self.leave_application:
			leave_application = frappe.get_doc("Leave Application", self.leave_application)
			if leave_application.docstatus == 1:
				leave_application.flags.ignore_permissions = True
				leave_application.cancel()


@frappe.whitelist()
def get_vacation_details(vacation_request):
	"""Get vacation details for populating rejoining form"""
	if not vacation_request:
		return {}

	vacation = frappe.get_doc("Vacation Request", vacation_request)
	return {
		"employee": vacation.employee,
		"employee_name": vacation.employee_name,
		"expected_rejoining_date": add_days(vacation.to_date, 1),
		"company": vacation.company,
		"department": vacation.department,
	}


@frappe.whitelist()
def get_last_rejoining_date(employee):
	"""
	Get the last rejoining date for an employee.
	First checks Employee Rejoining records, then falls back to opening balance.
	"""
	if not employee:
		return None

	# Check Employee Rejoining records
	last_rejoining = frappe.get_all(
		"Employee Rejoining",
		filters={"employee": employee, "docstatus": 1},
		fields=["actual_rejoining_date"],
		order_by="actual_rejoining_date desc",
		limit=1,
	)

	if last_rejoining:
		return last_rejoining[0].actual_rejoining_date

	# Fallback to opening balance in Employee
	opening_date = frappe.db.get_value(
		"Employee", employee, "opening_last_rejoining_date"
	)
	return opening_date
