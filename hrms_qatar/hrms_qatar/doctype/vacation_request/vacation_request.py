# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.workflow import get_workflow_name
from frappe.utils import add_days, cint, date_diff, flt, formatdate, getdate, get_link_to_form

from hrms.hr.doctype.leave_application.leave_application import (
	get_leave_balance_on,
	get_leave_details,
	get_number_of_leave_days,
	get_leave_allocation_records,
	is_lwp,
)
from hrms.hr.doctype.leave_block_list.leave_block_list import get_applicable_block_dates
from hrms.hr.utils import (
	get_holiday_dates_for_employee,
	set_employee_name,
	validate_active_employee,
	get_leave_period,
)


class VacationRequest(Document):
	def validate(self):
		validate_active_employee(self.employee)
		set_employee_name(self)
		self.validate_dates()
		self.validate_leave_details()
		self.calculate_total_days()
		self.validate_date_continuity()
		self.validate_balance_leaves()
		self.validate_leave_overlap()
		self.validate_max_days()
		self.show_block_day_warning()
		self.validate_block_days()
		self.validate_salary_processed_days()
		self.validate_attendance()
		self.validate_applicable_after()
		self.validate_for_self_approval()
		self.update_leave_balances()
		self.set_expected_rejoining_date()
		self.set_last_rejoining_date()

	def before_submit(self):
		if self.status in ["Open", "Cancelled"]:
			frappe.throw(_("Only Approved or Rejected Vacation Requests can be submitted"))

		if self.status == "Approved":
			self._resolve_leave_approver()

	def on_submit(self):
		if self.status == "Approved":
			self.create_leave_applications()
			self.create_air_ticket()

	def before_cancel(self):
		self.status = "Cancelled"

	def on_cancel(self):
		self.cancel_leave_applications()
		self.remove_draft_air_tickets()

	def create_air_ticket(self):
		"""Draft Air Ticket for HR to complete when the vacation includes a ticket."""
		from hrms_qatar.hrms_qatar.doctype.air_ticket.air_ticket import make_air_ticket_from_vacation_request

		ticket = make_air_ticket_from_vacation_request(self)
		if ticket:
			frappe.msgprint(
				_("Draft Air Ticket {0} created. Fill in the booking details and submit it.").format(
					get_link_to_form("Air Ticket", ticket)
				),
				indicator="blue",
				alert=True,
			)

	def remove_draft_air_tickets(self):
		for name in frappe.get_all(
			"Air Ticket", filters={"vacation_request": self.name, "docstatus": 0}, pluck="name"
		):
			frappe.delete_doc("Air Ticket", name, ignore_permissions=True)
		booked = frappe.get_all(
			"Air Ticket", filters={"vacation_request": self.name, "docstatus": 1}, pluck="name"
		)
		if booked:
			frappe.msgprint(
				_("Air Ticket {0} is still booked for this vacation. Cancel it if the ticket was not used.").format(
					", ".join(get_link_to_form("Air Ticket", n) for n in booked)
				),
				indicator="orange",
			)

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

		# Restrict backdated leave application
		if frappe.db.get_single_value("HR Settings", "restrict_backdated_leave_application"):
			if self.from_date and getdate(self.from_date) < getdate():
				allowed_role = frappe.db.get_single_value(
					"HR Settings", "role_allowed_to_create_backdated_leave_application"
				)
				user = frappe.get_doc("User", frappe.session.user)
				user_roles = [d.role for d in user.roles]
				if not allowed_role:
					frappe.throw(
						_("Backdated Leave Application is restricted. Please set the {} in {}").format(
							frappe.bold(_("Role Allowed to Create Backdated Leave Application")),
							get_link_to_form("HR Settings", "HR Settings", _("HR Settings")),
						)
					)

				if allowed_role and allowed_role not in user_roles:
					frappe.throw(
						_("Only users with the {0} role can create backdated leave applications").format(
							_(allowed_role)
						)
					)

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

			# Validate dates across allocation
			if not is_lwp(row.leave_type):
				self.validate_dates_across_allocation(row)
				self.validate_back_dated_application(row)

			# Validate optional leave
			if frappe.db.get_value("Leave Type", row.leave_type, "is_optional_leave"):
				self.validate_optional_leave(row)

	def validate_dates_across_allocation(self, row):
		if frappe.db.get_value("Leave Type", row.leave_type, "allow_negative"):
			return

		alloc_on_from_date = self._get_leave_allocation_record(row.leave_type, row.from_date)
		alloc_on_to_date = self._get_leave_allocation_record(row.leave_type, row.to_date)

		if not (alloc_on_from_date or alloc_on_to_date):
			frappe.throw(
				_("Row {0}: Application period cannot be outside leave allocation period for {1}").format(
					row.idx, frappe.bold(row.leave_type)
				)
			)
		elif alloc_on_from_date and alloc_on_to_date and alloc_on_from_date.name != alloc_on_to_date.name:
			frappe.throw(
				_("Row {0}: Application period cannot be across two allocation records for {1}").format(
					row.idx, frappe.bold(row.leave_type)
				)
			)

	def _get_leave_allocation_record(self, leave_type, date):
		LeaveAllocation = frappe.qb.DocType("Leave Allocation")
		allocation = (
			frappe.qb.from_(LeaveAllocation)
			.select(LeaveAllocation.name, LeaveAllocation.from_date, LeaveAllocation.to_date)
			.where(
				(LeaveAllocation.employee == self.employee)
				& (LeaveAllocation.leave_type == leave_type)
				& (LeaveAllocation.docstatus == 1)
				& ((getdate(date) >= LeaveAllocation.from_date) & (getdate(date) <= LeaveAllocation.to_date))
			)
		).run(as_dict=True)

		return allocation[0] if allocation else None

	def validate_back_dated_application(self, row):
		future_allocation = frappe.db.sql(
			"""select name, from_date from `tabLeave Allocation`
			where employee=%s and leave_type=%s and docstatus=1 and from_date > %s
			and carry_forward=1""",
			(self.employee, row.leave_type, row.to_date),
			as_dict=1,
		)

		if future_allocation:
			frappe.throw(
				_(
					"Row {0}: Leave cannot be applied/cancelled before {1}, as leave balance has already been carry-forwarded in the future leave allocation record {2}"
				).format(row.idx, formatdate(future_allocation[0].from_date), future_allocation[0].name)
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

	def validate_balance_leaves(self):
		for row in self.leave_details:
			if flt(row.days) <= 0:
				frappe.throw(
					_(
						"Row {0}: The day(s) on which you are applying for leave are holidays. You need not apply for leave."
					).format(row.idx)
				)

			if is_lwp(row.leave_type):
				continue

			leave_balance = get_leave_balance_on(
				self.employee,
				row.leave_type,
				row.from_date,
				row.to_date,
				consider_all_leaves_in_the_allocation_period=True,
				for_consumption=True,
			)
			leave_balance_for_consumption = flt(leave_balance.get("leave_balance_for_consumption"))

			if self.status != "Rejected" and (
				leave_balance_for_consumption < flt(row.days) or not leave_balance_for_consumption
			):
				if frappe.db.get_value("Leave Type", row.leave_type, "allow_negative"):
					frappe.msgprint(
						_("Row {0}: Warning: Insufficient leave balance for Leave Type {1}.").format(
							row.idx, frappe.bold(row.leave_type)
						),
						title=_("Warning"),
						indicator="orange",
					)
				else:
					frappe.throw(
						_("Row {0}: Insufficient leave balance for Leave Type {1}").format(
							row.idx, frappe.bold(row.leave_type)
						),
						title=_("Insufficient Balance"),
					)

	def validate_leave_overlap(self):
		for row in self.leave_details:
			overlapping = frappe.db.sql(
				"""
				SELECT name, leave_type, from_date, to_date
				FROM `tabLeave Application`
				WHERE employee = %s
					AND docstatus < 2
					AND status IN ('Open', 'Approved')
					AND to_date >= %s AND from_date <= %s
				""",
				(self.employee, row.from_date, row.to_date),
				as_dict=True,
			)

			if overlapping:
				form_link = get_link_to_form("Leave Application", overlapping[0].name)
				frappe.throw(
					_("Row {0}: Employee {1} has already applied for {2} between {3} and {4} : {5}").format(
						row.idx,
						self.employee,
						overlapping[0].leave_type,
						formatdate(overlapping[0].from_date),
						formatdate(overlapping[0].to_date),
						form_link,
					)
				)

			# Also check overlapping Vacation Requests
			overlapping_vacation = frappe.db.sql(
				"""
				SELECT vr.name
				FROM `tabVacation Request` vr
				INNER JOIN `tabVacation Leave Detail` vld ON vld.parent = vr.name
				WHERE vr.employee = %s
					AND vr.docstatus < 2
					AND vr.status IN ('Open', 'Approved')
					AND vr.name != %s
					AND vld.to_date >= %s AND vld.from_date <= %s
				""",
				(self.employee, self.name or "New Vacation Request", row.from_date, row.to_date),
				as_dict=True,
			)

			if overlapping_vacation:
				form_link = get_link_to_form("Vacation Request", overlapping_vacation[0].name)
				frappe.throw(
					_("Row {0}: Vacation Request {1} already exists for overlapping dates").format(
						row.idx, form_link
					)
				)

	def validate_max_days(self):
		for row in self.leave_details:
			max_days = frappe.db.get_value("Leave Type", row.leave_type, "max_continuous_days_allowed")
			if not max_days:
				continue

			if flt(row.days) > cint(max_days):
				frappe.throw(
					_("Row {0}: Leave of type {1} cannot be longer than {2} days.").format(
						row.idx, get_link_to_form("Leave Type", row.leave_type), max_days
					),
					title=_("Maximum Continuous Leaves Exceeded"),
				)

	def show_block_day_warning(self):
		for row in self.leave_details:
			block_dates = get_applicable_block_dates(
				row.from_date,
				row.to_date,
				self.employee,
				self.company,
				all_lists=True,
				leave_type=row.leave_type,
			)

			if block_dates:
				frappe.msgprint(
					_("Row {0}: Warning: Leave application contains following block dates").format(row.idx)
					+ ":"
				)
				for d in block_dates:
					frappe.msgprint(formatdate(d.block_date) + ": " + d.reason)

	def validate_block_days(self):
		for row in self.leave_details:
			block_dates = get_applicable_block_dates(
				row.from_date, row.to_date, self.employee, self.company, leave_type=row.leave_type
			)

			if block_dates and self.status == "Approved":
				frappe.throw(
					_("Row {0}: You are not authorized to approve leaves on Block Dates for {1}").format(
						row.idx, frappe.bold(row.leave_type)
					)
				)

	def validate_salary_processed_days(self):
		for row in self.leave_details:
			if not frappe.db.get_value("Leave Type", row.leave_type, "is_lwp"):
				continue

			last_processed_pay_slip = frappe.db.sql(
				"""
				select start_date, end_date from `tabSalary Slip`
				where docstatus = 1 and employee = %s
				and ((%s between start_date and end_date) or (%s between start_date and end_date))
				order by creation desc limit 1
			""",
				(self.employee, row.to_date, row.from_date),
			)

			if last_processed_pay_slip:
				frappe.throw(
					_(
						"Row {0}: Salary already processed for period between {1} and {2}, Leave application period cannot be between this date range."
					).format(
						row.idx,
						formatdate(last_processed_pay_slip[0][0]),
						formatdate(last_processed_pay_slip[0][1]),
					)
				)

	def validate_attendance(self):
		for row in self.leave_details:
			attendance_dates = frappe.get_all(
				"Attendance",
				filters=[
					["employee", "=", self.employee],
					["attendance_date", "between", [row.from_date, row.to_date]],
					["status", "in", ["Present", "Work From Home"]],
					["docstatus", "=", 1],
					["half_day_status", "!=", "Absent"],
				],
				fields=["name", "attendance_date"],
				order_by="attendance_date",
			)
			if attendance_dates:
				frappe.throw(
					_(
						"Row {0}: Attendance for employee {1} is already marked for the following dates: {2}"
					).format(
						row.idx,
						self.employee,
						(
							"<br><ul><li>"
							+ "</li><li>".join(
								get_link_to_form(
									"Attendance", a.name, label=formatdate(a.attendance_date)
								)
								for a in attendance_dates
							)
							+ "</li></ul>"
						),
					)
				)

	def validate_optional_leave(self, row):
		leave_period = get_leave_period(row.from_date, row.to_date, self.company)
		if not leave_period:
			frappe.throw(_("Row {0}: Cannot find active Leave Period").format(row.idx))
		optional_holiday_list = frappe.db.get_value(
			"Leave Period", leave_period[0]["name"], "optional_holiday_list"
		)
		if not optional_holiday_list:
			frappe.throw(
				_("Row {0}: Optional Holiday List not set for leave period {1}").format(
					row.idx, leave_period[0]["name"]
				)
			)
		day = getdate(row.from_date)
		while day <= getdate(row.to_date):
			if not frappe.db.exists(
				{"doctype": "Holiday", "parent": optional_holiday_list, "holiday_date": day}
			):
				frappe.throw(
					_("Row {0}: {1} is not in Optional Holiday List").format(row.idx, formatdate(day))
				)
			day = add_days(day, 1)

	def validate_applicable_after(self):
		for row in self.leave_details:
			leave_type = frappe.get_doc("Leave Type", row.leave_type)
			if leave_type.applicable_after > 0:
				date_of_joining = frappe.db.get_value("Employee", self.employee, "date_of_joining")
				number_of_days = date_diff(getdate(row.from_date), date_of_joining)
				if number_of_days >= 0 and number_of_days < leave_type.applicable_after:
					frappe.throw(
						_("Row {0}: {1} applicable after {2} calendar days from date of joining").format(
							row.idx, row.leave_type, leave_type.applicable_after
						)
					)

	def validate_for_self_approval(self):
		self_leave_approval_not_allowed = frappe.db.get_single_value(
			"HR Settings", "prevent_self_leave_approval"
		)
		employee_user = frappe.db.get_value("Employee", self.employee, "user_id")
		if (
			self_leave_approval_not_allowed
			and employee_user == frappe.session.user
			and not get_workflow_name("Vacation Request")
			and self.status == "Approved"
		):
			frappe.throw(_("Self-approval for leaves is not allowed"))

	def _resolve_leave_approver(self):
		"""Resolve and set a valid leave approver before submit."""
		if self.leave_approver and self.leave_approver != "None":
			return

		leave_approver = frappe.db.get_value("Employee", self.employee, "leave_approver")
		if not leave_approver:
			department = frappe.db.get_value("Employee", self.employee, "department")
			if department:
				leave_approver = frappe.db.get_value(
					"Department Approver",
					{"parent": department, "parentfield": "leave_approvers"},
					"approver"
				)
		if not leave_approver:
			frappe.throw(
				_("Cannot submit: No Leave Approver found for employee {0}. "
				  "Please set a Leave Approver on the Employee or Department.").format(self.employee)
			)

		self.leave_approver = leave_approver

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
