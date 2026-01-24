# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, date_diff, flt, getdate


class EmployeeRejoining(Document):
	def validate(self):
		self.set_expected_rejoining_date()
		self.calculate_rejoining_status()

	def on_submit(self):
		if self.rejoining_status == "Late" and self.create_leave_for_late_days:
			self.create_late_leave_application()
		elif self.rejoining_status == "Early":
			self.process_early_return()

	def on_cancel(self):
		self.cancel_leave_application()
		if self.rejoining_status == "Early":
			self.restore_cancelled_attendance()
			self.cancel_early_return_adjustments()

	def set_expected_rejoining_date(self):
		"""Set expected rejoining date from vacation request"""
		if self.vacation_request and not self.expected_rejoining_date:
			vacation_to_date = frappe.db.get_value(
				"Vacation Request", self.vacation_request, "to_date"
			)
			if vacation_to_date:
				self.expected_rejoining_date = add_days(vacation_to_date, 1)

	def calculate_rejoining_status(self):
		"""Calculate if employee rejoined on time, early, or late"""
		if not self.expected_rejoining_date or not self.actual_rejoining_date:
			return

		expected = getdate(self.expected_rejoining_date)
		actual = getdate(self.actual_rejoining_date)

		# Reset both fields
		self.days_late = 0
		self.days_early = 0

		if actual < expected:
			self.rejoining_status = "Early"
			self.days_early = date_diff(expected, actual)
		elif actual > expected:
			self.rejoining_status = "Late"
			self.days_late = date_diff(actual, expected)
		else:
			self.rejoining_status = "On Time"

	def process_early_return(self):
		"""Process early return: cancel attendance and create leave adjustments"""
		# Cancel attendance for unused dates
		self.cancel_attendance_for_unused_dates()

		# Create leave adjustments
		self.create_leave_adjustments()

		# Add comments to vacation request
		self.add_comment_to_vacation_request()

	def cancel_attendance_for_unused_dates(self):
		"""Cancel attendance records for unused vacation dates"""
		if not self.vacation_request:
			return

		# Get attendance records between actual rejoining date and expected (exclusive)
		# These are the unused vacation dates where attendance was marked as "On Leave"
		attendance_records = frappe.get_all(
			"Attendance",
			filters=[
				["employee", "=", self.employee],
				["attendance_date", ">=", self.actual_rejoining_date],
				["attendance_date", "<", self.expected_rejoining_date],
				["docstatus", "=", 1],
			],
			fields=["name", "attendance_date", "status"],
		)

		if not attendance_records:
			return

		cancelled_count = 0
		for record in attendance_records:
			attendance = frappe.get_doc("Attendance", record.name)
			attendance.flags.ignore_permissions = True
			attendance.cancel()

			# Add comment to attendance
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Info",
					"reference_doctype": "Attendance",
					"reference_name": record.name,
					"content": f"Cancelled due to early return from vacation. Employee Rejoining: {self.name}",
				}
			).insert(ignore_permissions=True)

			cancelled_count += 1

		if cancelled_count > 0:
			frappe.msgprint(
				_("Cancelled {0} Attendance record(s) for unused vacation dates").format(
					cancelled_count
				),
				alert=True,
				indicator="orange",
			)

	def create_leave_adjustments(self):
		"""Create Leave Allocation adjustments for early return based on HR input"""
		if not self.early_return_adjustments:
			return

		adjustments_created = 0
		for row in self.early_return_adjustments:
			if not row.adjustment_days or flt(row.adjustment_days) <= 0:
				continue

			# Skip LWP - no balance to restore
			if row.is_lwp:
				continue

			# Get employee's leave allocation for this leave type
			allocation = self.get_current_leave_allocation(row.leave_type)
			if not allocation:
				frappe.msgprint(
					_("No active Leave Allocation found for {0}. Skipping adjustment.").format(
						row.leave_type
					),
					alert=True,
					indicator="yellow",
				)
				continue

			# Update allocation by adding adjustment days
			allocation_doc = frappe.get_doc("Leave Allocation", allocation)
			new_leaves = flt(allocation_doc.new_leaves_allocated) + flt(row.adjustment_days)

			allocation_doc.db_set("new_leaves_allocated", new_leaves)
			allocation_doc.db_set("total_leaves_allocated", flt(allocation_doc.total_leaves_allocated) + flt(row.adjustment_days))

			# Add comment to allocation
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Info",
					"reference_doctype": "Leave Allocation",
					"reference_name": allocation,
					"content": f"Added {row.adjustment_days} days due to early return from vacation. Employee Rejoining: {self.name}",
				}
			).insert(ignore_permissions=True)

			# Store reference to allocation
			row.db_set("leave_adjustment", allocation)
			adjustments_created += 1

			# Add comment to leave application if exists
			if row.leave_application:
				frappe.get_doc(
					{
						"doctype": "Comment",
						"comment_type": "Info",
						"reference_doctype": "Leave Application",
						"reference_name": row.leave_application,
						"content": f"Unused days ({row.unused_from_date} to {row.unused_to_date}): {row.adjustment_days} days restored to leave balance. Employee Rejoining: {self.name}",
					}
				).insert(ignore_permissions=True)

		if adjustments_created > 0:
			frappe.msgprint(
				_("Created {0} Leave Adjustment(s)").format(adjustments_created),
				alert=True,
				indicator="green",
			)

	def get_current_leave_allocation(self, leave_type):
		"""Get current active leave allocation for the employee and leave type"""
		allocations = frappe.get_all(
			"Leave Allocation",
			filters={
				"employee": self.employee,
				"leave_type": leave_type,
				"docstatus": 1,
				"from_date": ["<=", self.actual_rejoining_date],
				"to_date": [">=", self.actual_rejoining_date],
			},
			fields=["name"],
			order_by="to_date desc",
			limit=1,
		)
		return allocations[0].name if allocations else None

	def add_comment_to_vacation_request(self):
		"""Add comment to vacation request about early return"""
		if self.vacation_request:
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Info",
					"reference_doctype": "Vacation Request",
					"reference_name": self.vacation_request,
					"content": f"Employee returned early on {self.actual_rejoining_date} ({self.days_early} days early). Employee Rejoining: {self.name}",
				}
			).insert(ignore_permissions=True)

	def restore_cancelled_attendance(self):
		"""Restore cancelled attendance by amending and submitting"""
		if not self.vacation_request:
			return

		# Get cancelled attendance records for the unused vacation dates
		cancelled_attendance = frappe.get_all(
			"Attendance",
			filters=[
				["employee", "=", self.employee],
				["attendance_date", ">=", self.actual_rejoining_date],
				["attendance_date", "<", self.expected_rejoining_date],
				["docstatus", "=", 2],  # Cancelled
			],
			fields=["name", "attendance_date", "status", "leave_type", "leave_application"],
			order_by="attendance_date asc",
		)

		if not cancelled_attendance:
			return

		restored_count = 0
		for record in cancelled_attendance:
			# Create amended attendance document
			original_doc = frappe.get_doc("Attendance", record.name)
			amended_doc = frappe.copy_doc(original_doc)
			amended_doc.amended_from = record.name
			amended_doc.docstatus = 0
			amended_doc.flags.ignore_permissions = True
			amended_doc.insert()
			amended_doc.submit()

			# Add comment to the new attendance
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Info",
					"reference_doctype": "Attendance",
					"reference_name": amended_doc.name,
					"content": f"Restored (amended) due to cancellation of Employee Rejoining: {self.name}",
				}
			).insert(ignore_permissions=True)

			restored_count += 1

		if restored_count > 0:
			frappe.msgprint(
				_("Restored {0} Attendance record(s) by creating amended documents").format(
					restored_count
				),
				alert=True,
				indicator="green",
			)

	def cancel_early_return_adjustments(self):
		"""Reverse leave adjustments made for early return"""
		if not self.early_return_adjustments:
			return

		for row in self.early_return_adjustments:
			if not row.leave_adjustment or row.is_lwp:
				continue

			# Get the allocation and reverse the adjustment
			allocation_doc = frappe.get_doc("Leave Allocation", row.leave_adjustment)
			new_leaves = flt(allocation_doc.new_leaves_allocated) - flt(row.adjustment_days)
			total_leaves = flt(allocation_doc.total_leaves_allocated) - flt(row.adjustment_days)

			allocation_doc.db_set("new_leaves_allocated", new_leaves)
			allocation_doc.db_set("total_leaves_allocated", total_leaves)

			# Add comment
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Info",
					"reference_doctype": "Leave Allocation",
					"reference_name": row.leave_adjustment,
					"content": f"Reversed {row.adjustment_days} days adjustment due to cancellation of Employee Rejoining: {self.name}",
				}
			).insert(ignore_permissions=True)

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
def get_early_return_adjustments(vacation_request, actual_rejoining_date):
	"""
	Get leave details from vacation request that have unused days
	for populating early return adjustments child table.
	"""
	if not vacation_request or not actual_rejoining_date:
		return []

	actual_date = getdate(actual_rejoining_date)
	vacation = frappe.get_doc("Vacation Request", vacation_request)

	adjustments = []
	for row in vacation.leave_details:
		row_from = getdate(row.from_date)
		row_to = getdate(row.to_date)

		# Check if this leave detail has unused days
		# Unused days are from actual_rejoining_date to row_to_date
		if actual_date <= row_to:
			# This leave type has unused days
			unused_from = max(actual_date, row_from)
			unused_to = row_to

			# Calculate unused days
			unused_days = date_diff(unused_to, unused_from) + 1

			# Check if leave type is LWP
			is_lwp = frappe.db.get_value("Leave Type", row.leave_type, "is_lwp") or 0

			adjustments.append({
				"leave_type": row.leave_type,
				"is_lwp": is_lwp,
				"leave_application": row.leave_application,
				"unused_from_date": unused_from,
				"unused_to_date": unused_to,
				"suggested_days": flt(unused_days, 1),
				"adjustment_days": 0 if is_lwp else flt(unused_days, 1),
			})

	return adjustments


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
