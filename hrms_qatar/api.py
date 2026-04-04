import frappe
from frappe import _
from frappe.rate_limiter import rate_limit


def _verify_employee(employee_code, qid, date_of_birth):
	"""Verify that employee_code, custom_qid, and date_of_birth all match a single Employee record."""
	if not employee_code or not qid or not date_of_birth:
		frappe.throw(_("All fields are required."), frappe.ValidationError)

	employee = frappe.db.get_value(
		"Employee",
		{
			"name": employee_code,
			"custom_qid": qid,
			"date_of_birth": date_of_birth,
		},
		"name",
	)

	if not employee:
		frappe.throw(
			_("Invalid credentials. Please check your Employee Code, QID, and Date of Birth."),
			frappe.ValidationError,
		)

	return employee


def _get_latest_salary_slip(employee):
	"""Get the latest submitted Salary Slip for the given employee."""
	salary_slip = frappe.db.get_value(
		"Salary Slip",
		{
			"employee": employee,
			"docstatus": 1,
		},
		"name",
		order_by="posting_date desc, creation desc",
	)

	if not salary_slip:
		frappe.throw(
			_("No submitted salary slip found for this employee."),
			frappe.DoesNotExistError,
		)

	return salary_slip


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def validate_salary_slip_access(employee_code, qid, date_of_birth):
	"""Validate employee credentials and check that a salary slip exists."""
	employee = _verify_employee(employee_code, qid, date_of_birth)
	_get_latest_salary_slip(employee)
	return {"success": True}


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=5, seconds=60)
def download_salary_slip(employee_code, qid, date_of_birth):
	"""Verify employee credentials and return the latest salary slip as PDF."""
	employee = _verify_employee(employee_code, qid, date_of_birth)
	salary_slip_name = _get_latest_salary_slip(employee)

	frappe.flags.ignore_permissions = True
	try:
		pdf_content = frappe.get_print(
			"Salary Slip",
			salary_slip_name,
			as_pdf=True,
		)
	finally:
		frappe.flags.ignore_permissions = False

	frappe.local.response.filename = f"Salary-Slip-{salary_slip_name}.pdf"
	frappe.local.response.filecontent = pdf_content
	frappe.local.response.type = "pdf"
