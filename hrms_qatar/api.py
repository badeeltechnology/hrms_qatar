import frappe
from frappe import _
from frappe.rate_limiter import rate_limit


def _verify_employee(employee_code, qid):
	"""Verify that employee_code and custom_qid match a single Employee record."""
	if not employee_code or not qid:
		frappe.throw(_("All fields are required."), frappe.ValidationError)

	employee = frappe.db.get_value(
		"Employee",
		{
			"name": employee_code,
			"custom_qid": qid,
		},
		"name",
		cache=False,
	)

	if not employee:
		frappe.throw(
			_("Employee Code and QID do not match. Please verify and try again."),
			frappe.ValidationError,
		)

	return employee


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def get_salary_slips(employee_code, qid):
	"""Return list of submitted salary slips for the employee."""
	employee = _verify_employee(employee_code, qid)

	slips = frappe.get_all(
		"Salary Slip",
		filters={"employee": employee, "docstatus": 1},
		fields=["name", "posting_date", "start_date", "end_date", "net_pay"],
		order_by="posting_date desc, creation desc",
		ignore_permissions=True,
	)

	if not slips:
		frappe.throw(
			_("No submitted salary slips found for this employee."),
			frappe.DoesNotExistError,
		)

	return slips


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def download_salary_slip(employee_code, qid, salary_slip=None):
	"""Verify employee credentials and return the latest salary slip as PDF."""
	employee = _verify_employee(employee_code, qid)

	if not salary_slip:
		# Get the latest submitted salary slip
		salary_slip = frappe.db.get_value(
			"Salary Slip",
			{"employee": employee, "docstatus": 1},
			"name",
			order_by="posting_date desc, creation desc",
		)
	else:
		# Verify the salary slip belongs to this employee
		salary_slip = frappe.db.get_value(
			"Salary Slip",
			{"name": salary_slip, "employee": employee, "docstatus": 1},
			"name",
		)

	if not salary_slip:
		frappe.throw(
			_("No submitted salary slip found."),
			frappe.DoesNotExistError,
		)

	original_user = frappe.session.user
	frappe.set_user("Administrator")
	try:
		pdf_content = frappe.get_print(
			"Salary Slip",
			salary_slip,
			as_pdf=True,
		)
	finally:
		frappe.set_user(original_user)

	frappe.local.response.filename = f"Salary-Slip-{salary_slip}.pdf"
	frappe.local.response.filecontent = pdf_content
	frappe.local.response.type = "download"
