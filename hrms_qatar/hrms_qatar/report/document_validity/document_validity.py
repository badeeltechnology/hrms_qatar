# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import getdate, date_diff, today


def execute(filters=None):
	filters = filters or {}
	settings = frappe.get_single("HRMS Qatar Settings")
	report_items = settings.get("document_validity_report_items", [])

	if not report_items:
		frappe.msgprint(_("Please configure Document Validity Report columns in HRMS Qatar Settings"))
		return [], []

	columns = get_columns()
	data, summary_data = get_data(filters, report_items)
	message = get_summary_message(summary_data)
	chart = get_chart_data(summary_data)

	return columns, data, message, chart


def get_columns():
	"""Fixed columns for one-row-per-document layout."""
	return [
		{
			"fieldname": "employee",
			"label": _("Employee Code"),
			"fieldtype": "Data",
			"width": 100,
		},
		{
			"fieldname": "employee_name",
			"label": _("Employee Name"),
			"fieldtype": "Data",
			"width": 180,
		},
		{
			"fieldname": "department",
			"label": _("Department"),
			"fieldtype": "Link",
			"options": "Department",
			"width": 150,
		},
		{
			"fieldname": "document_type",
			"label": _("Document Type"),
			"fieldtype": "Data",
			"width": 120,
		},
		{
			"fieldname": "document_number",
			"label": _("Document Number"),
			"fieldtype": "Data",
			"width": 140,
		},
		{
			"fieldname": "expiry_date",
			"label": _("Expiry Date"),
			"fieldtype": "Date",
			"width": 110,
		},
		{
			"fieldname": "days_remaining",
			"label": _("Days"),
			"fieldtype": "Int",
			"width": 80,
		},
		{
			"fieldname": "status",
			"label": _("Status"),
			"fieldtype": "Data",
			"width": 100,
		},
	]


def get_data(filters, report_items):
	"""Fetch employee data with one row per document."""
	# Build employee filters
	employee_filters = {"status": "Active"}

	if filters.get("company"):
		employee_filters["company"] = filters.get("company")

	if filters.get("department"):
		employee_filters["department"] = filters.get("department")

	if filters.get("employee"):
		employee_filters["name"] = filters.get("employee")

	# Build list of fields to fetch
	fields = ["name as employee", "employee_name", "department"]
	for item in report_items:
		if item.document_field:
			fields.append(item.document_field)
		fields.append(item.expiry_field)

	# Fetch employees
	employees = frappe.get_all(
		"Employee",
		filters=employee_filters,
		fields=fields,
		order_by="employee_name",
	)

	today_date = getdate(today())
	data = []
	summary_data = {"expired": 0, "critical": 0, "warning": 0, "valid": 0, "no_date": 0}

	# Filter by document type if specified
	doc_type_filter = filters.get("document_type")
	status_filter = filters.get("status")

	for emp in employees:
		for item in report_items:
			# Skip if document type filter doesn't match
			if doc_type_filter and item.label != doc_type_filter:
				continue

			expiry_date = emp.get(item.expiry_field)
			document_number = emp.get(item.document_field) if item.document_field else None

			# Calculate days and status
			if expiry_date:
				days_remaining = date_diff(expiry_date, today_date)
				status = get_status(days_remaining, item.danger_days or 7, item.warning_days or 30)
			else:
				days_remaining = None
				status = "No Date"

			# Update summary counts
			if status == "Expired":
				summary_data["expired"] += 1
			elif status == "Critical":
				summary_data["critical"] += 1
			elif status == "Warning":
				summary_data["warning"] += 1
			elif status == "Valid":
				summary_data["valid"] += 1
			else:
				summary_data["no_date"] += 1

			# Skip if status filter doesn't match
			if status_filter and status != status_filter:
				continue

			data.append({
				"employee": emp.employee,
				"employee_name": emp.employee_name,
				"department": emp.department,
				"document_type": item.label,
				"document_number": document_number,
				"expiry_date": expiry_date,
				"days_remaining": days_remaining,
				"status": status,
				"danger_days": item.danger_days or 7,
				"warning_days": item.warning_days or 30,
			})

	# Sort by days_remaining (expired first, then by urgency)
	data.sort(key=lambda x: (x["days_remaining"] is None, x["days_remaining"] or 0))

	return data, summary_data


def get_status(days, danger_days, warning_days):
	"""Determine status based on days remaining."""
	if days < 0:
		return "Expired"
	elif days <= danger_days:
		return "Critical"
	elif days <= warning_days:
		return "Warning"
	else:
		return "Valid"


def get_summary_message(summary_data):
	"""Generate HTML summary cards."""
	return f"""
	<div style="display: flex; gap: 15px; margin-bottom: 20px; flex-wrap: wrap;">
		<div style="background: #d32f2f; color: white; padding: 15px 25px; border-radius: 8px; min-width: 120px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['expired']}</div>
			<div style="font-size: 12px; text-transform: uppercase; letter-spacing: 1px;">Expired</div>
		</div>
		<div style="background: #ff5722; color: white; padding: 15px 25px; border-radius: 8px; min-width: 120px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['critical']}</div>
			<div style="font-size: 12px; text-transform: uppercase; letter-spacing: 1px;">Critical</div>
		</div>
		<div style="background: #ffc107; color: #000; padding: 15px 25px; border-radius: 8px; min-width: 120px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['warning']}</div>
			<div style="font-size: 12px; text-transform: uppercase; letter-spacing: 1px;">Warning</div>
		</div>
		<div style="background: #4caf50; color: white; padding: 15px 25px; border-radius: 8px; min-width: 120px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['valid']}</div>
			<div style="font-size: 12px; text-transform: uppercase; letter-spacing: 1px;">Valid</div>
		</div>
		<div style="background: #9e9e9e; color: white; padding: 15px 25px; border-radius: 8px; min-width: 120px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['no_date']}</div>
			<div style="font-size: 12px; text-transform: uppercase; letter-spacing: 1px;">No Date</div>
		</div>
	</div>
	"""


def get_chart_data(summary_data):
	"""Return donut chart data for document validity status."""
	return {
		"data": {
			"labels": ["Expired", "Critical", "Warning", "Valid"],
			"datasets": [
				{
					"values": [
						summary_data["expired"],
						summary_data["critical"],
						summary_data["warning"],
						summary_data["valid"],
					]
				}
			],
		},
		"type": "donut",
		"colors": ["#d32f2f", "#ff5722", "#ffc107", "#4caf50"],
		"height": 280,
	}


@frappe.whitelist()
def get_document_types():
	"""Get configured document types for filter dropdown."""
	settings = frappe.get_single("HRMS Qatar Settings")
	report_items = settings.get("document_validity_report_items", [])
	return [item.label for item in report_items]
