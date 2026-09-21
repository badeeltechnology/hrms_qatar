# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import now_datetime


# ──────────────────────────────────────────────────────────
# Settings & checks
# ──────────────────────────────────────────────────────────

def is_custom_approval_enabled():
	return frappe.db.get_single_value("HRMS Qatar Settings", "enable_custom_approval")


@frappe.whitelist()
def check_custom_approval_enabled():
	return is_custom_approval_enabled()


def validate_approval_before_submit(doc, method):
	"""Block direct submission if custom approval is required but not completed."""
	if not is_custom_approval_enabled():
		return

	if not is_approval_applicable(doc.doctype):
		return

	employee = doc.get("employee") if doc.meta.has_field("employee") else getattr(doc, "employee", None)
	if not employee:
		return

	# Check if employee has an approval flow assigned
	flow = get_approval_flow_for_employee(employee, doc.doctype)
	if not flow:
		return

	# Check if there's an approved DAR for this document
	approved = frappe.db.exists("Document Approval Request", {
		"reference_doctype": doc.doctype,
		"reference_name": doc.name,
		"status": "Approved",
	})

	if not approved:
		frappe.throw(
			_("This document must be approved through the Approval Flow before submission. Please use 'Submit for Approval' button."),
			title=_("Approval Required"),
		)


def is_approval_applicable(doctype):
	"""Check if custom approval is enabled and applicable for this document type."""
	if not is_custom_approval_enabled():
		return False

	flows = frappe.get_all("Approval Flow", filters={"is_active": 1}, pluck="name")
	for flow_name in flows:
		docs = frappe.get_all(
			"Approval Flow Document",
			filters={"parent": flow_name, "parentfield": "applicable_documents"},
			pluck="document_type",
		)
		# Empty applicable_documents = applies to all
		if not docs:
			return True
		if doctype in docs:
			return True

	return False


@frappe.whitelist()
def check_approval_applicable(doctype):
	return is_approval_applicable(doctype)


def get_approval_flow_for_employee(employee, doctype=None):
	flow_name = frappe.db.get_value("Employee", employee, "approval_flow")
	if not flow_name:
		return None

	flow = frappe.get_cached_doc("Approval Flow", flow_name)
	if not flow.is_active:
		return None

	if doctype and flow.applicable_documents:
		applicable = [d.document_type for d in flow.applicable_documents if d.is_active]
		if applicable and doctype not in applicable:
			return None

	return flow


# ──────────────────────────────────────────────────────────
# Core approval operations
# ──────────────────────────────────────────────────────────

@frappe.whitelist()
def submit_for_approval(reference_doctype, reference_name):
	"""Start the approval process for any document."""
	if not is_approval_applicable(reference_doctype):
		frappe.throw(_("Custom approval is not enabled for {0}").format(reference_doctype))

	doc = frappe.get_doc(reference_doctype, reference_name)
	if doc.docstatus != 0:
		frappe.throw(_("Document is already submitted or cancelled"))

	# Check if already submitted for approval
	existing = frappe.db.exists("Document Approval Request", {
		"reference_doctype": reference_doctype,
		"reference_name": reference_name,
		"status": "Pending",
	})
	if existing:
		frappe.throw(_("This document is already submitted for approval"))

	employee = doc.get("employee") if doc.meta.has_field("employee") else getattr(doc, "employee", None)
	if not employee:
		frappe.throw(_("Document must have an employee field"))

	flow = get_approval_flow_for_employee(employee, reference_doctype)
	if not flow:
		frappe.throw(
			_("No active Approval Flow is configured for this employee. Please contact HR.")
		)

	employee_user = frappe.db.get_value("Employee", employee, "user_id")

	# Create the Document Approval Request
	dar = frappe.new_doc("Document Approval Request")
	dar.reference_doctype = reference_doctype
	dar.reference_name = reference_name
	dar.employee = employee
	dar.employee_name = doc.get("employee_name") or frappe.db.get_value("Employee", employee, "employee_name")
	dar.company = doc.get("company")
	dar.approval_flow = flow.name
	dar.status = "Pending"

	# Populate approval levels
	for level_row in flow.levels:
		approver_name = level_row.approver_name or frappe.db.get_value(
			"User", level_row.approver, "full_name"
		)
		dar.append("approvals", {
			"level": level_row.level,
			"role_label": level_row.role_label,
			"approver": level_row.approver,
			"approver_name": approver_name,
			"status": "Pending",
		})

	# Auto-skip levels where approver is the employee
	for row in dar.approvals:
		if row.approver == employee_user:
			row.status = "Skipped"
			row.action_date = now_datetime()
			row.remarks = "Auto-skipped (same as applicant)"

	# Set current approver to first pending level
	_advance_to_next_level(dar)
	dar.insert(ignore_permissions=True)

	# Sync status to source document custom fields
	_sync_status_to_source(dar)

	# Create Workflow Action for Action Center
	_create_workflow_action(dar)

	# Notify
	_notify_next_approver(dar)

	frappe.msgprint(
		_("Submitted for approval. Pending with {0}").format(
			frappe.bold(dar.current_approver_name)
		),
		alert=True,
		indicator="blue",
	)

	return dar


@frappe.whitelist()
def process_approval_action(reference_doctype, reference_name, action, remarks=None):
	"""Process approve/reject action on any document."""
	user = frappe.session.user

	dar = _get_active_dar(reference_doctype, reference_name)
	if not dar:
		frappe.throw(_("No pending approval found for this document"))

	if not _can_approve(dar, user):
		frappe.throw(_("You are not authorized to take this action"))

	current_row = None
	for row in dar.approvals:
		if row.level == dar.current_level and row.status == "Pending":
			current_row = row
			break

	if not current_row:
		frappe.throw(_("No pending approval found at the current level"))

	# Complete current Workflow Action
	_complete_workflow_action(dar)

	if action == "approve":
		current_row.status = "Approved"
		current_row.action_date = now_datetime()
		current_row.remarks = remarks or ""

		_add_comment_to_source(dar, "Approved", current_row.role_label, current_row.approver_name, remarks)

		# Auto-skip subsequent levels with same approver
		for row in dar.approvals:
			if row.level > dar.current_level and row.status == "Pending" and row.approver == user:
				row.status = "Skipped"
				row.action_date = now_datetime()
				row.remarks = "Auto-skipped (already approved at Level {})".format(dar.current_level)

		has_next = _advance_to_next_level(dar)

		if not has_next:
			dar.status = "Approved"
			dar.current_approver = None
			dar.current_approver_name = None
			dar.current_level = None
			dar.current_role_label = None
			dar.save(ignore_permissions=True)
			_sync_status_to_source(dar)
			_submit_source_document(dar)
			_notify_approval_complete(dar)
		else:
			dar.save(ignore_permissions=True)
			_sync_status_to_source(dar)
			_create_workflow_action(dar)
			_notify_next_approver(dar)

	elif action == "reject":
		if not remarks:
			frappe.throw(_("Please provide a reason for rejection"))

		flow = frappe.get_cached_doc("Approval Flow", dar.approval_flow)
		flow_level = next((l for l in flow.levels if l.level == dar.current_level), None)
		if flow_level and not flow_level.can_reject:
			frappe.throw(_("This approval level is not authorized to reject"))

		current_row.status = "Rejected"
		current_row.action_date = now_datetime()
		current_row.remarks = remarks

		_add_comment_to_source(dar, "Rejected", current_row.role_label, current_row.approver_name, remarks)

		dar.status = "Rejected"
		dar.current_approver = None
		dar.current_approver_name = None
		dar.current_level = None
		dar.current_role_label = None
		dar.save(ignore_permissions=True)
		_sync_status_to_source(dar)
		_notify_rejection(dar, current_row)

	status_msg = _("Approved") if action == "approve" else _("Rejected")
	frappe.msgprint(status_msg, alert=True, indicator="green" if action == "approve" else "red")
	return dar


@frappe.whitelist()
def hr_override_reject_action(reference_doctype, reference_name, remarks):
	"""HR Manager override rejection."""
	user = frappe.session.user
	if "HR Manager" not in frappe.get_roles(user) and user != "Administrator":
		frappe.throw(_("Only HR Manager can override rejection"))

	dar = _get_active_dar(reference_doctype, reference_name)
	if not dar:
		frappe.throw(_("No pending approval found for this document"))

	_complete_workflow_action(dar)

	for row in dar.approvals:
		if row.status == "Pending":
			row.status = "Rejected"
			row.action_date = now_datetime()
			row.remarks = "HR Override: {}".format(remarks)
			row.approver = user
			row.approver_name = frappe.db.get_value("User", user, "full_name")
			break

	dar.status = "Rejected"
	dar.current_approver = None
	dar.current_approver_name = None
	dar.current_level = None
	dar.current_role_label = None
	dar.save(ignore_permissions=True)
	_sync_status_to_source(dar)

	reject_row = next((r for r in dar.approvals if r.status == "Rejected"), dar.approvals[-1])
	_add_comment_to_source(dar, "Rejected", "HR Manager", reject_row.approver_name, "HR Override: {}".format(remarks))
	_notify_rejection(dar, reject_row)

	frappe.msgprint(_("Rejected by HR override"), alert=True, indicator="red")
	return dar


@frappe.whitelist()
def resend_for_approval(reference_doctype, reference_name):
	"""Reset a rejected DAR and restart the approval flow from level 1."""
	dar = _get_dar(reference_doctype, reference_name)
	if not dar:
		frappe.throw(_("No approval request found for this document"))

	if dar.status != "Rejected":
		frappe.throw(_("Only rejected documents can be resent for approval"))

	doc = frappe.get_doc(reference_doctype, reference_name)
	if doc.docstatus != 0:
		frappe.throw(_("Document is already submitted or cancelled"))

	# Complete any leftover open workflow actions
	_complete_workflow_action(dar)

	# Refresh approval flow levels in case they changed
	flow = get_approval_flow_for_employee(dar.employee, reference_doctype)
	if not flow:
		frappe.throw(
			_("No active Approval Flow is configured for this employee. Please contact HR.")
		)

	employee_user = frappe.db.get_value("Employee", dar.employee, "user_id")

	# Reset all approval rows
	dar.approvals = []
	for level_row in flow.levels:
		approver_name = level_row.approver_name or frappe.db.get_value(
			"User", level_row.approver, "full_name"
		)
		dar.append("approvals", {
			"level": level_row.level,
			"role_label": level_row.role_label,
			"approver": level_row.approver,
			"approver_name": approver_name,
			"status": "Pending",
		})

	# Auto-skip levels where approver is the employee
	for row in dar.approvals:
		if row.approver == employee_user:
			row.status = "Skipped"
			row.action_date = now_datetime()
			row.remarks = "Auto-skipped (same as applicant)"

	dar.status = "Pending"
	_advance_to_next_level(dar)
	dar.save(ignore_permissions=True)

	_sync_status_to_source(dar)
	_create_workflow_action(dar)
	_notify_next_approver(dar)

	resender_name = frappe.db.get_value("User", frappe.session.user, "full_name")
	_add_comment_to_source(dar, "Resent", None, resender_name)

	frappe.msgprint(
		_("Resent for approval. Pending with {0}").format(
			frappe.bold(dar.current_approver_name)
		),
		alert=True,
		indicator="blue",
	)

	return dar


@frappe.whitelist()
def get_approval_data(reference_doctype, reference_name):
	"""Get approval data for a document — used by the shared JS."""
	dar = _get_dar(reference_doctype, reference_name)
	if not dar:
		return None

	return {
		"name": dar.name,
		"status": dar.status,
		"current_approver": dar.current_approver,
		"current_approver_name": dar.current_approver_name,
		"current_level": dar.current_level,
		"current_role_label": dar.current_role_label,
		"approval_flow": dar.approval_flow,
		"approvals": [
			{
				"level": r.level,
				"role_label": r.role_label,
				"approver": r.approver,
				"approver_name": r.approver_name,
				"status": r.status,
				"action_date": str(r.action_date) if r.action_date else None,
				"remarks": r.remarks,
			}
			for r in dar.approvals
		],
	}


@frappe.whitelist()
def get_approval_flow_preview(employee):
	flow = get_approval_flow_for_employee(employee)
	if not flow:
		return None

	return {
		"name": flow.name,
		"title": flow.title,
		"levels": [
			{
				"level": l.level,
				"role_label": l.role_label,
				"approver": l.approver,
				"approver_name": l.approver_name or frappe.db.get_value("User", l.approver, "full_name"),
			}
			for l in flow.levels
		],
	}


# ──────────────────────────────────────────────────────────
# Internal helpers
# ──────────────────────────────────────────────────────────

def _get_dar(reference_doctype, reference_name):
	"""Get the most recent Document Approval Request for a document."""
	name = frappe.db.get_value(
		"Document Approval Request",
		{"reference_doctype": reference_doctype, "reference_name": reference_name},
		"name",
		order_by="creation desc",
	)
	if name:
		return frappe.get_doc("Document Approval Request", name)
	return None


def _get_active_dar(reference_doctype, reference_name):
	"""Get the active (Pending) Document Approval Request."""
	name = frappe.db.get_value(
		"Document Approval Request",
		{
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"status": "Pending",
		},
		"name",
	)
	if name:
		return frappe.get_doc("Document Approval Request", name)
	return None


def _can_approve(dar, user=None):
	if not user:
		user = frappe.session.user
	if user == "Administrator":
		return True
	if dar.status != "Pending":
		return False
	return dar.current_approver == user


def _advance_to_next_level(dar):
	for row in dar.approvals:
		if row.status == "Pending":
			dar.current_level = row.level
			dar.current_approver = row.approver
			dar.current_approver_name = row.approver_name
			dar.current_role_label = row.role_label
			return True
	return False


def _sync_status_to_source(dar):
	"""Sync approval_status and current_approver to source document custom fields."""
	dt = dar.reference_doctype
	dn = dar.reference_name

	# Ensure custom fields exist on the source doctype
	_ensure_custom_fields(dt)

	status_map = {"Pending": "Pending Approval", "Approved": "Approved", "Rejected": "Rejected"}
	approval_status = status_map.get(dar.status, "Draft")

	frappe.db.set_value(dt, dn, {
		"custom_approval_status": approval_status,
		"custom_current_approver": dar.current_approver_name or dar.current_approver or "",
	}, update_modified=False)


def _submit_source_document(dar):
	"""Submit the source document after full approval."""
	doc = frappe.get_doc(dar.reference_doctype, dar.reference_name)
	if doc.docstatus == 0:
		doc.flags.ignore_permissions = True
		# Set status to Approved before submit so on_submit validation passes
		if doc.meta.has_field("status"):
			doc.status = "Approved"
		try:
			doc.save()
			doc.submit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error(
				title="Auto-submit failed after approval",
				message=f"{dar.reference_doctype} {dar.reference_name}"
			)
			frappe.throw(
				_("Approval complete but auto-submit failed: {0}").format(
					frappe.get_traceback(with_context=False).strip().split("\n")[-1]
				),
				title=_("Submit Failed"),
			)


def _ensure_custom_fields(doctype):
	"""Create custom_approval_status and custom_current_approver fields if missing."""
	if frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": "custom_approval_status"}):
		return

	# Create approval_status
	frappe.get_doc({
		"doctype": "Custom Field",
		"dt": doctype,
		"module": "Hrms Qatar",
		"fieldname": "custom_approval_status",
		"fieldtype": "Data",
		"label": "Approval Status",
		"insert_after": "amended_from",
		"read_only": 1,
		"no_copy": 1,
		"in_list_view": 0,
		"in_standard_filter": 1,
		"search_index": 1,
	}).insert(ignore_permissions=True)

	# Create current_approver
	frappe.get_doc({
		"doctype": "Custom Field",
		"dt": doctype,
		"module": "Hrms Qatar",
		"fieldname": "custom_current_approver",
		"fieldtype": "Data",
		"label": "Current Approver",
		"insert_after": "custom_approval_status",
		"read_only": 1,
		"no_copy": 1,
		"hidden": 1,
		"search_index": 1,
	}).insert(ignore_permissions=True)

	frappe.clear_cache(doctype=doctype)


def _add_comment_to_source(dar, action, role_label, approver_name, remarks=None):
	"""Add a comment on the source document so it appears in the timeline."""
	if action == "Approved":
		content = _("{0} ({1}) approved this document").format(
			frappe.bold(approver_name), role_label
		)
		if remarks:
			content += "<br>" + _("Remarks: {0}").format(remarks)
	elif action == "Rejected":
		content = _("{0} ({1}) rejected this document").format(
			frappe.bold(approver_name), role_label
		)
		if remarks:
			content += "<br>" + _("Reason: {0}").format(remarks)
	elif action == "Resent":
		content = _("Approval restarted from Level 1 by {0}").format(
			frappe.bold(approver_name)
		)
	else:
		return

	frappe.get_doc(dar.reference_doctype, dar.reference_name).add_comment(
		"Comment", content
	)


# ──────────────────────────────────────────────────────────
# Workflow Action integration (Action Center)
# ──────────────────────────────────────────────────────────

def _create_workflow_action(dar):
	if not dar.current_approver:
		return

	# Don't create duplicate — check if open action already exists
	existing = frappe.db.exists("Workflow Action", {
		"reference_doctype": dar.reference_doctype,
		"reference_name": dar.reference_name,
		"status": "Open",
		"user": dar.current_approver,
	})
	if existing:
		return

	workflow_state = "Pending {} Approval".format(dar.current_role_label or "")

	user_roles = frappe.get_roles(dar.current_approver)
	approval_roles = [r for r in user_roles if r not in (
		"All", "Guest", "Administrator", "System Manager"
	)]
	if not approval_roles:
		approval_roles = ["All"]

	wa = frappe.get_doc({
		"doctype": "Workflow Action",
		"reference_doctype": dar.reference_doctype,
		"reference_name": dar.reference_name,
		"workflow_state": workflow_state,
		"status": "Open",
		"user": dar.current_approver,
	})

	for role in approval_roles[:3]:
		wa.append("permitted_roles", {"role": role})

	wa.insert(ignore_permissions=True)


def _complete_workflow_action(dar):
	open_actions = frappe.get_all(
		"Workflow Action",
		filters={
			"reference_doctype": dar.reference_doctype,
			"reference_name": dar.reference_name,
			"status": "Open",
			"user": ["is", "set"],
		},
		pluck="name",
	)

	for action_name in open_actions:
		frappe.db.set_value(
			"Workflow Action", action_name,
			{"status": "Completed", "completed_by": frappe.session.user, "modified": now_datetime()},
			update_modified=False,
		)


def workflow_action_permission_query(user):
	if not user:
		user = frappe.session.user
	if user == "Administrator":
		return ""
	return """(`tabWorkflow Action`.`user` IS NULL OR `tabWorkflow Action`.`user` = '{user}')""".format(
		user=frappe.db.escape(user, percent=False)
	)


def workflow_action_has_permission(doc, ptype=None, user=None):
	if not user:
		user = frappe.session.user
	if user == "Administrator":
		return True
	if doc.user:
		return doc.user == user
	return None


# ──────────────────────────────────────────────────────────
# Notifications
# ──────────────────────────────────────────────────────────

def _notify_next_approver(dar):
	if not dar.current_approver:
		return

	frappe.publish_realtime(
		"eval_js",
		'frappe.show_alert({message: __("New approval pending"), indicator: "blue"})',
		user=dar.current_approver,
	)

	notification = frappe.new_doc("Notification Log")
	notification.for_user = dar.current_approver
	notification.from_user = frappe.session.user
	notification.type = "Alert"
	notification.document_type = dar.reference_doctype
	notification.document_name = dar.reference_name
	notification.subject = _("{0} from {1} requires your approval ({2})").format(
		dar.reference_doctype, frappe.bold(dar.employee_name), dar.current_role_label or ""
	)
	notification.insert(ignore_permissions=True)

	_send_email(dar, dar.current_approver, "pending")


def _notify_approval_complete(dar):
	employee_user = frappe.db.get_value("Employee", dar.employee, "user_id")
	if not employee_user:
		return

	notification = frappe.new_doc("Notification Log")
	notification.for_user = employee_user
	notification.from_user = frappe.session.user
	notification.type = "Alert"
	notification.document_type = dar.reference_doctype
	notification.document_name = dar.reference_name
	notification.subject = _("Your {0} {1} has been approved").format(
		dar.reference_doctype, frappe.bold(dar.reference_name)
	)
	notification.insert(ignore_permissions=True)

	_send_email(dar, employee_user, "approved")


def _notify_rejection(dar, rejection_row):
	employee_user = frappe.db.get_value("Employee", dar.employee, "user_id")
	if not employee_user:
		return

	notification = frappe.new_doc("Notification Log")
	notification.for_user = employee_user
	notification.from_user = frappe.session.user
	notification.type = "Alert"
	notification.document_type = dar.reference_doctype
	notification.document_name = dar.reference_name
	notification.subject = _("Your {0} {1} has been rejected by {2}: {3}").format(
		dar.reference_doctype,
		frappe.bold(dar.reference_name),
		rejection_row.approver_name,
		rejection_row.remarks,
	)
	notification.insert(ignore_permissions=True)

	_send_email(dar, employee_user, "rejected")


def _send_email(dar, recipient, event_type):
	if not recipient:
		return

	email = frappe.db.get_value("User", recipient, "email")
	if not email:
		return

	if event_type == "pending":
		subject = _("{0} from {1} - Approval Required").format(dar.reference_doctype, dar.employee_name)
		message = _("{0} from {1} ({2}) requires your approval.").format(
			dar.reference_doctype, dar.employee_name, dar.reference_name
		)
	elif event_type == "approved":
		subject = _("Your {0} has been Approved").format(dar.reference_doctype)
		message = _("Your {0} ({1}) has been fully approved.").format(dar.reference_doctype, dar.reference_name)
	elif event_type == "rejected":
		subject = _("Your {0} has been Rejected").format(dar.reference_doctype)
		message = _("Your {0} ({1}) has been rejected.").format(dar.reference_doctype, dar.reference_name)
	else:
		return

	link = frappe.utils.get_url_to_form(dar.reference_doctype, dar.reference_name)
	message += "<br><br><a href='{}'>{}</a>".format(link, _("View Document"))

	try:
		frappe.sendmail(
			recipients=[email], subject=subject, message=message,
			reference_doctype=dar.reference_doctype, reference_name=dar.reference_name,
			now=True,
		)
	except Exception:
		frappe.log_error("Failed to send approval email")
