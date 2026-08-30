import frappe
from hrms_qatar.hrms_qatar.approval_utils import is_custom_approval_enabled


@frappe.whitelist()
def get_approvals():
	if not is_custom_approval_enabled():
		return []

	user = frappe.session.user

	results = frappe.get_all(
		"Document Approval Request",
		filters={
			"status": "Pending",
			"current_approver": user,
		},
		fields=[
			"name", "reference_doctype", "reference_name",
			"employee", "employee_name", "company",
			"current_level", "current_role_label", "creation",
		],
		order_by="creation desc",
	)

	return results
