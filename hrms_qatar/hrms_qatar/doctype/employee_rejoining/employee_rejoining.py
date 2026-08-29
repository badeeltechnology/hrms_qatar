# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, date_diff, flt, getdate


class EmployeeRejoining(Document):
	def validate(self):
		self.set_expected_rejoining_date()
		self.validate_actual_rejoining_date()
		self.validate_duplicate_rejoining()
		self.calculate_rejoining_status()

	def on_submit(self):
		if self.rejoining_status == "Late" and self.create_leave_for_late_days:
			self.create_late_leave_application()
		elif self.rejoining_status == "Early":
			self.cancel_attendance_for_unused_dates()
			self.create_leave_adjustments()
			self.add_comment_to_vacation_request()

	def on_cancel(self):
		if self.leave_application:
			doc = frappe.get_doc("Leave Application", self.leave_application)
			if doc.docstatus == 1:
				doc.flags.ignore_permissions = True
				doc.cancel()

		if self.rejoining_status == "Early":
			self.cancel_early_return_adjustments()
			self.recreate_attendance_for_unused_dates()

	def set_expected_rejoining_date(self):
		if self.vacation_request and not self.expected_rejoining_date:
			to_date = frappe.db.get_value("Vacation Request", self.vacation_request, "to_date")
			if to_date:
				self.expected_rejoining_date = add_days(to_date, 1)

	def validate_actual_rejoining_date(self):
		if not self.vacation_request or not self.actual_rejoining_date:
			return

		from_date = frappe.db.get_value("Vacation Request", self.vacation_request, "from_date")
		if from_date and getdate(self.actual_rejoining_date) <= getdate(from_date):
			frappe.throw(
				_("Actual Rejoining Date must be after vacation start date ({0})").format(
					frappe.format(from_date, {"fieldtype": "Date"})
				)
			)

	def validate_duplicate_rejoining(self):
		if not self.vacation_request:
			return

		existing = frappe.db.exists(
			"Employee Rejoining",
			{
				"vacation_request": self.vacation_request,
				"docstatus": ["<", 2],
				"name": ["!=", self.name],
			},
		)
		if existing:
			frappe.throw(
				_("Employee Rejoining {0} already exists for Vacation Request {1}").format(
					existing, self.vacation_request
				)
			)

	def calculate_rejoining_status(self):
		if not self.expected_rejoining_date or not self.actual_rejoining_date:
			return

		expected = getdate(self.expected_rejoining_date)
		actual = getdate(self.actual_rejoining_date)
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

	def cancel_attendance_for_unused_dates(self):
		if not self.vacation_request:
			return

		records = frappe.get_all(
			"Attendance",
			filters=[
				["employee", "=", self.employee],
				["attendance_date", ">=", self.actual_rejoining_date],
				["attendance_date", "<", self.expected_rejoining_date],
				["docstatus", "=", 1],
			],
			pluck="name",
		)

		for name in records:
			doc = frappe.get_doc("Attendance", name)
			doc.flags.ignore_permissions = True
			doc.cancel()
			doc.add_comment("Info", f"Cancelled due to early return. Employee Rejoining: {self.name}")

		if records:
			frappe.msgprint(
				_("Cancelled {0} Attendance record(s)").format(len(records)),
				alert=True,
				indicator="orange",
			)

	def recreate_attendance_for_unused_dates(self):
		if not self.early_return_adjustments:
			return

		count = 0
		for row in self.early_return_adjustments:
			if not row.unused_from_date or not row.unused_to_date:
				continue

			current_date = getdate(row.unused_from_date)
			end_date = getdate(row.unused_to_date)

			while current_date <= end_date:
				existing = frappe.db.exists(
					"Attendance",
					{"employee": self.employee, "attendance_date": current_date, "docstatus": 1},
				)
				if not existing:
					attendance = frappe.new_doc("Attendance")
					attendance.employee = self.employee
					attendance.attendance_date = current_date
					attendance.status = "On Leave"
					attendance.leave_type = row.leave_type
					if row.leave_application:
						attendance.leave_application = row.leave_application
					attendance.flags.ignore_permissions = True
					attendance.insert()
					attendance.submit()
					count += 1

				current_date = add_days(current_date, 1)

		if count:
			frappe.msgprint(
				_("Recreated {0} Attendance record(s)").format(count), alert=True, indicator="green"
			)

	def create_leave_adjustments(self):
		if not self.early_return_adjustments:
			return

		count = 0
		for row in self.early_return_adjustments:
			if not row.adjustment_days or flt(row.adjustment_days) <= 0:
				continue

			allocation = self.get_current_leave_allocation(row.leave_type)
			if not allocation:
				frappe.msgprint(
					_("No active Leave Allocation found for {0}").format(row.leave_type),
					alert=True,
					indicator="yellow",
				)
				continue

			adjustment = frappe.new_doc("Leave Adjustment")
			adjustment.employee = self.employee
			adjustment.leave_type = row.leave_type
			adjustment.leave_allocation = allocation
			adjustment.adjustment_type = "Allocate"
			adjustment.leaves_to_adjust = flt(row.adjustment_days)
			adjustment.posting_date = self.actual_rejoining_date
			adjustment.reason_for_adjustment = f"Early return from vacation. Employee Rejoining: {self.name}"
			adjustment.flags.ignore_permissions = True
			adjustment.insert()
			adjustment.submit()

			row.db_set("leave_adjustment", adjustment.name)
			count += 1

			if row.leave_application:
				frappe.get_doc("Leave Application", row.leave_application).add_comment(
					"Info",
					f"Unused days: {row.adjustment_days} restored via {adjustment.name}. Employee Rejoining: {self.name}",
				)

		if count:
			frappe.msgprint(
				_("Created {0} Leave Adjustment(s)").format(count), alert=True, indicator="green"
			)

	def get_current_leave_allocation(self, leave_type):
		allocation = frappe.get_all(
			"Leave Allocation",
			filters={
				"employee": self.employee,
				"leave_type": leave_type,
				"docstatus": 1,
				"from_date": ["<=", self.actual_rejoining_date],
				"to_date": [">=", self.actual_rejoining_date],
			},
			pluck="name",
			limit=1,
		)
		return allocation[0] if allocation else None

	def add_comment_to_vacation_request(self):
		if self.vacation_request:
			frappe.get_doc("Vacation Request", self.vacation_request).add_comment(
				"Info",
				f"Employee returned early on {self.actual_rejoining_date} ({self.days_early} days early). Employee Rejoining: {self.name}",
			)

	def cancel_early_return_adjustments(self):
		if not self.early_return_adjustments:
			return

		count = 0
		for row in self.early_return_adjustments:
			if not row.leave_adjustment:
				continue

			doc = frappe.get_doc("Leave Adjustment", row.leave_adjustment)
			if doc.docstatus == 1:
				doc.flags.ignore_permissions = True
				doc.cancel()
				count += 1

		if count:
			frappe.msgprint(
				_("Cancelled {0} Leave Adjustment(s)").format(count), alert=True, indicator="orange"
			)

	def create_late_leave_application(self):
		if not self.leave_type_for_late_days:
			frappe.throw(_("Please select Leave Type for Late Days"))

		if self.days_late <= 0:
			return

		leave_approver = frappe.db.get_value("Vacation Request", self.vacation_request, "leave_approver")
		if not leave_approver:
			leave_approver = frappe.db.get_value("Employee", self.employee, "leave_approver")

		leave = frappe.new_doc("Leave Application")
		leave.employee = self.employee
		leave.leave_type = self.leave_type_for_late_days
		leave.from_date = self.expected_rejoining_date
		leave.to_date = add_days(self.actual_rejoining_date, -1)
		leave.description = f"Late rejoining from vacation ({self.vacation_request})"
		leave.leave_approver = leave_approver
		leave.status = "Approved"
		leave.posting_date = self.posting_date
		leave.follow_via_email = 0
		leave.flags.ignore_permissions = True
		leave.insert()
		leave.submit()

		self.db_set("leave_application", leave.name)
		frappe.msgprint(
			_("Created Leave Application {0} for {1} late days").format(leave.name, self.days_late),
			alert=True,
			indicator="green",
		)


@frappe.whitelist()
def get_vacation_details(vacation_request):
	if not vacation_request:
		return {}

	doc = frappe.get_doc("Vacation Request", vacation_request)
	return {
		"employee": doc.employee,
		"employee_name": doc.employee_name,
		"expected_rejoining_date": add_days(doc.to_date, 1),
		"company": doc.company,
		"department": doc.department,
	}


@frappe.whitelist()
def get_early_return_adjustments(vacation_request, actual_rejoining_date):
	from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days

	if not vacation_request or not actual_rejoining_date:
		return []

	actual_date = getdate(actual_rejoining_date)
	vacation = frappe.get_doc("Vacation Request", vacation_request)
	adjustments = []

	for row in vacation.leave_details:
		row_from = getdate(row.from_date)
		row_to = getdate(row.to_date)

		if actual_date <= row_to:
			unused_from = max(actual_date, row_from)
			unused_to = row_to

			if actual_date <= row_from:
				unused_days = row.days
			else:
				unused_days = get_number_of_leave_days(
					vacation.employee, row.leave_type, unused_from, unused_to
				)

			is_lwp = frappe.db.get_value("Leave Type", row.leave_type, "is_lwp") or 0

			leave_application = None
			if row.leave_application:
				if frappe.db.get_value("Leave Application", row.leave_application, "docstatus") == 1:
					leave_application = row.leave_application

			adjustments.append({
				"leave_type": row.leave_type,
				"is_lwp": is_lwp,
				"leave_application": leave_application,
				"unused_from_date": unused_from,
				"unused_to_date": unused_to,
				"suggested_days": flt(unused_days, 1),
				"adjustment_days": flt(unused_days, 1),
			})

	return adjustments


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_vacation_requests_without_rejoining(doctype, txt, searchfield, start, page_len, filters):
	employee = filters.get("employee")

	existing = frappe.get_all(
		"Employee Rejoining",
		filters={"docstatus": ["<", 2]},
		pluck="vacation_request",
	)

	conditions = ["vr.docstatus = 1", "vr.status = 'Approved'"]
	if employee:
		conditions.append(f"vr.employee = {frappe.db.escape(employee)}")
	if existing:
		conditions.append(f"vr.name NOT IN ({', '.join([frappe.db.escape(v) for v in existing])})")
	if txt:
		conditions.append(f"(vr.name LIKE %(txt)s OR vr.employee_name LIKE %(txt)s)")

	return frappe.db.sql(
		f"""
		SELECT vr.name, vr.employee_name, vr.from_date, vr.to_date
		FROM `tabVacation Request` vr
		WHERE {' AND '.join(conditions)}
		ORDER BY vr.from_date DESC
		LIMIT %(page_len)s OFFSET %(start)s
		""",
		{"txt": f"%{txt}%", "start": start, "page_len": page_len},
		as_list=True,
	)


@frappe.whitelist()
def get_last_rejoining_date(employee):
	if not employee:
		return None

	result = frappe.get_all(
		"Employee Rejoining",
		filters={"employee": employee, "docstatus": 1},
		fields=["actual_rejoining_date"],
		order_by="actual_rejoining_date desc",
		limit=1,
	)

	if result:
		return result[0].actual_rejoining_date

	return frappe.db.get_value("Employee", employee, "opening_last_rejoining_date")
