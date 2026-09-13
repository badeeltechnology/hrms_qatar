"""
One-time patch: Create Leave Applications for submitted Vacation Requests
that are missing them (due to earlier bug where submit errors were swallowed).

Usage:
    bench --site <site> execute hrms_qatar.patches.create_missing_leave_applications.execute
"""

import frappe
from frappe import _
from frappe.utils import flt


def execute():
	records = frappe.db.sql("""
		SELECT vr.name as vr_name, vr.employee, vr.employee_name, vr.leave_approver,
			vr.posting_date, vr.description, vr.company,
			vld.idx, vld.leave_type, vld.from_date, vld.to_date, vld.days,
			vld.name as row_name, vld.leave_application
		FROM `tabVacation Request` vr
		INNER JOIN `tabVacation Leave Detail` vld ON vld.parent = vr.name
		WHERE vr.docstatus = 1 AND vr.status = 'Approved'
		AND (vld.leave_application IS NULL OR vld.leave_application = '' OR vld.leave_application = 'None')
		ORDER BY vr.name, vld.idx
	""", as_dict=True)

	if not records:
		print("No missing leave applications found. All good!")
		return

	print(f"Found {len(records)} leave detail row(s) without leave applications:\n")

	created = 0
	errors = 0

	for r in records:
		approver = _resolve_approver(r)
		if not approver:
			print(f"  SKIP {r.vr_name} Row {r.idx}: {r.employee_name} - No leave approver found")
			errors += 1
			continue

		# Check if a leave application already exists for this exact period
		existing = frappe.db.exists("Leave Application", {
			"employee": r.employee,
			"leave_type": r.leave_type,
			"from_date": r.from_date,
			"to_date": r.to_date,
			"docstatus": 1,
		})

		if existing:
			# Link existing leave application
			frappe.db.set_value(
				"Vacation Leave Detail", r.row_name,
				"leave_application", existing,
				update_modified=False
			)
			print(f"  LINK {r.vr_name} Row {r.idx}: {r.employee_name} -> existing {existing}")
			created += 1
			continue

		try:
			leave = frappe.new_doc("Leave Application")
			leave.employee = r.employee
			leave.leave_type = r.leave_type
			leave.from_date = r.from_date
			leave.to_date = r.to_date
			leave.description = r.description or ""
			leave.leave_approver = approver
			leave.status = "Approved"
			leave.posting_date = r.posting_date
			leave.follow_via_email = 0
			leave.flags.ignore_permissions = True
			leave.insert()
			leave.submit()

			frappe.db.set_value(
				"Vacation Leave Detail", r.row_name,
				"leave_application", leave.name,
				update_modified=False
			)

			print(f"  OK   {r.vr_name} Row {r.idx}: {r.employee_name} | "
				f"{r.leave_type} {r.from_date} to {r.to_date} ({flt(r.days)} days) -> {leave.name}")
			created += 1

		except Exception as e:
			print(f"  ERR  {r.vr_name} Row {r.idx}: {r.employee_name} | {str(e)}")
			frappe.db.rollback()
			errors += 1

	frappe.db.commit()
	print(f"\nDone: {created} created/linked, {errors} errors")


def _resolve_approver(r):
	"""Resolve leave approver: vacation request > employee > department."""
	approver = r.leave_approver
	if approver and approver != "None":
		return approver

	approver = frappe.db.get_value("Employee", r.employee, "leave_approver")
	if approver:
		return approver

	department = frappe.db.get_value("Employee", r.employee, "department")
	if department:
		approver = frappe.db.get_value(
			"Department Approver",
			{"parent": department, "parentfield": "leave_approvers"},
			"approver"
		)

	return approver
