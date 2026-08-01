# Copyright (c) 2024, Badeel Technology and contributors
# For license information, please see license.txt

import json
import frappe
from frappe import _
from frappe.utils import flt, getdate
from datetime import datetime

from hrms_qatar.hrms_qatar.wps_utils import calculate_salary_breakdowns


def execute(filters=None):
	filters = filters or {}
	wps_format = filters.get("wps_format", "V1 - Simple")

	if wps_format == "V2 - Detailed":
		columns = get_columns_v2()
	else:
		columns = get_columns_v1()

	data = get_data(filters)
	return columns, data


def get_data(filters):
	"""Fetch salary slip data and format for WPS."""
	data = []
	wps_format = filters.get("wps_format", "V1 - Simple")

	# Get WPS Settings
	settings = get_wps_settings()

	# Build query
	ss = frappe.qb.DocType("Salary Slip")
	emp = frappe.qb.DocType("Employee")

	query = (
		frappe.qb.from_(ss)
		.inner_join(emp).on(emp.name == ss.employee)
		.select(
			emp.custom_qatar_id.as_("qid_no"),
			emp.bank_ac_no.as_("bank_ac_no"),
			emp.iban.as_("iban"),
			emp.bank_name.as_("bank_name"),
			ss.name.as_("name"),
			ss.employee.as_("employee"),
			ss.employee_name.as_("employee_name"),
			ss.payroll_frequency.as_("payroll_frequency"),
			ss.payment_days.as_("payment_days"),
			ss.net_pay.as_("net_salary"),
			ss.total_deduction.as_("total_deduction"),
			ss.gross_pay.as_("gross_pay")
		)
		.where(ss.docstatus == 1)
	)

	# Apply filters
	if filters.get("company"):
		query = query.where(ss.company == filters.get("company"))
	if filters.get("from_date"):
		query = query.where(ss.start_date >= filters.get("from_date"))
	if filters.get("to_date"):
		query = query.where(ss.end_date <= filters.get("to_date"))
	if filters.get("department"):
		query = query.where(ss.department == filters.get("department"))
	if filters.get("bank"):
		query = query.where(emp.bank == filters.get("bank"))
	if filters.get("branch"):
		query = query.where(emp.branch == filters.get("branch"))
	if filters.get("salary_mode"):
		query = query.where(emp.salary_mode == filters.get("salary_mode"))
	if filters.get("payroll_entry"):
		payroll_entries = filters.get("payroll_entry")
		if isinstance(payroll_entries, str):
			payroll_entries = [payroll_entries]
		query = query.where(ss.payroll_entry.isin(payroll_entries))

	records = query.run(as_dict=True)

	# Calculate totals
	total_salary = sum(flt(r.get("net_salary", 0)) for r in records)
	total_records = len(records)

	# Get salary month
	if filters.get("from_date"):
		salary_date = getdate(filters.get("from_date"))
		month_name = salary_date.strftime("%B")
		year = salary_date.strftime("%Y")
		salary_month = salary_date.strftime("%Y%m")
	else:
		today = datetime.today()
		month_name = today.strftime("%B")
		year = today.strftime("%Y")
		salary_month = today.strftime("%Y%m")

	# Build header row
	today = datetime.today()
	now = datetime.now()

	header_row = {
		"sno": settings.get("employer_eid", ""),
		"qid_no": today.strftime("%Y%m%d"),
		"visa_id": now.strftime("%H%M"),
		"employee_name": settings.get("payer_eid", ""),
		"bank_short_name": settings.get("payer_qid", ""),
		"iban": settings.get("payer_bank_short_name", ""),
		"salary_frequency": settings.get("payer_iban", ""),
		"working_days": salary_month,
		"net_salary": total_salary,
		"basic_salary": total_records,
	}

	if wps_format == "V2 - Detailed":
		header_row.update({
			"housing_allowance": "",
			"food_allowance": "",
			"transportation_allowance": "",
			"ot_allowance": "",
			"extra_hours": settings.get("sif_version", "1.0"),
			"extra_income": "",
			"total_deduction": "",
			"payment_type": "",
			"comments": "",
		})
	else:
		header_row.update({
			"extra_hours": settings.get("sif_version", "1.0"),
			"extra_income": "",
			"total_deduction": "",
			"payment_type": "",
			"comments": "",
		})

	data.append(header_row)

	# Build title row
	if wps_format == "V2 - Detailed":
		title_row = {
			"sno": "Record Sequence",
			"qid_no": "Employee QID",
			"visa_id": "Employee Visa ID",
			"employee_name": "Employee Name",
			"bank_short_name": "Employee Bank Short Name",
			"iban": "Employee Account",
			"salary_frequency": "Salary Frequency",
			"working_days": "Number of Working Days",
			"net_salary": "Net Salary",
			"basic_salary": "Basic Salary",
			"housing_allowance": "Housing Allowance",
			"food_allowance": "Food Allowance",
			"transportation_allowance": "Transportation Allowance",
			"ot_allowance": "OT Allowance",
			"extra_hours": "Extra Hours",
			"extra_income": "Extra Income",
			"total_deduction": "Deductions",
			"payment_type": "Payment Type",
			"comments": "Notes / Comments",
		}
	else:
		title_row = {
			"sno": "Record Sequence",
			"qid_no": "Employee QID",
			"visa_id": "Employee Visa ID",
			"employee_name": "Employee Name",
			"bank_short_name": "Employee Bank Short Name",
			"iban": "Employee Account",
			"salary_frequency": "Salary Frequency",
			"working_days": "Number of Working Days",
			"net_salary": "Net Salary",
			"basic_salary": "Basic Salary",
			"extra_hours": "Extra Hours",
			"extra_income": "Extra Income",
			"total_deduction": "Deductions",
			"payment_type": "Payment Type",
			"comments": "Notes / Comments",
		}

	data.append(title_row)

	# Build employee rows
	for idx, row in enumerate(records, 1):
		# Get bank short name
		bank_short_name = ""
		if row.get("bank_name"):
			bank_short_name = frappe.db.get_value("Bank", row.get("bank_name"), "swift_number") or row.get("bank_name")[:3].upper()

		# Salary frequency
		salary_freq = "M" if row.get("payroll_frequency") == "Monthly" else "M"

		# Working days
		working_days = int(row.get("payment_days") or 0)

		# Get salary breakdowns
		salary_breakdown = calculate_salary_breakdowns(row, wps_format)

		emp_row = {
			"sno": idx,
			"qid_no": row.get("qid_no") or "",
			"visa_id": "",
			"employee_name": (row.get("employee_name") or "")[:20],  # Truncate to 20 chars
			"bank_short_name": bank_short_name,
			"iban": row.get("iban") or row.get("bank_ac_no") or "",
			"salary_frequency": salary_freq,
			"working_days": working_days,
			"net_salary": flt(row.get("net_salary"), 2),
			"basic_salary": flt(salary_breakdown.get("basic_salary"), 2),
			"total_deduction": flt(row.get("total_deduction"), 2),
			"payment_type": "Normal Payment",
			"comments": f"Salary For {month_name} {year}",
		}

		if wps_format == "V2 - Detailed":
			emp_row.update({
				"housing_allowance": flt(salary_breakdown.get("housing_allowance"), 2),
				"food_allowance": flt(salary_breakdown.get("food_allowance"), 2),
				"transportation_allowance": flt(salary_breakdown.get("transportation_allowance"), 2),
				"ot_allowance": flt(salary_breakdown.get("ot_allowance"), 2),
				"extra_hours": 0,
				"extra_income": flt(salary_breakdown.get("extra_income"), 2),
			})
		else:
			emp_row.update({
				"extra_hours": 0,
				"extra_income": flt(salary_breakdown.get("extra_income"), 2),
			})

		data.append(emp_row)

	return data


def get_wps_settings():
	"""Get WPS Settings."""
	try:
		settings = frappe.get_single("WPS Settings")
		return {
			"employer_eid": settings.employer_eid or "",
			"payer_eid": settings.payer_eid or "",
			"payer_qid": settings.payer_qid or "",
			"payer_bank_short_name": settings.payer_bank_short_name or "",
			"payer_iban": settings.payer_iban or "",
			"sif_version": settings.sif_version or "1.0",
		}
	except Exception:
		return {
			"employer_eid": "",
			"payer_eid": "",
			"payer_qid": "",
			"payer_bank_short_name": "",
			"payer_iban": "",
			"sif_version": "1.0",
		}


def get_columns_v1():
	"""Return columns for V1 (Simple) format."""
	return [
		{"label": _("Employer EID"), "fieldname": "sno", "fieldtype": "Data", "width": 120},
		{"label": _("File Creation Date"), "fieldname": "qid_no", "fieldtype": "Data", "width": 120},
		{"label": _("File Creation Time"), "fieldname": "visa_id", "fieldtype": "Data", "width": 100},
		{"label": _("Payer EID"), "fieldname": "employee_name", "fieldtype": "Data", "width": 180},
		{"label": _("Payer QID"), "fieldname": "bank_short_name", "fieldtype": "Data", "width": 100},
		{"label": _("Payer Bank"), "fieldname": "iban", "fieldtype": "Data", "width": 100},
		{"label": _("Payer IBAN"), "fieldname": "salary_frequency", "fieldtype": "Data", "width": 150},
		{"label": _("Salary Month"), "fieldname": "working_days", "fieldtype": "Data", "width": 100},
		{"label": _("Total Salaries"), "fieldname": "net_salary", "fieldtype": "Currency", "width": 120},
		{"label": _("Basic Salary"), "fieldname": "basic_salary", "fieldtype": "Currency", "width": 120},
		{"label": _("Extra Hours"), "fieldname": "extra_hours", "fieldtype": "Float", "width": 100},
		{"label": _("Extra Income"), "fieldname": "extra_income", "fieldtype": "Currency", "width": 120},
		{"label": _("Deductions"), "fieldname": "total_deduction", "fieldtype": "Currency", "width": 100},
		{"label": _("Payment Type"), "fieldname": "payment_type", "fieldtype": "Data", "width": 120},
		{"label": _("Comments"), "fieldname": "comments", "fieldtype": "Data", "width": 200},
	]


def get_columns_v2():
	"""Return columns for V2 (Detailed) format."""
	return [
		{"label": _("Employer EID"), "fieldname": "sno", "fieldtype": "Data", "width": 120},
		{"label": _("File Creation Date"), "fieldname": "qid_no", "fieldtype": "Data", "width": 120},
		{"label": _("File Creation Time"), "fieldname": "visa_id", "fieldtype": "Data", "width": 100},
		{"label": _("Payer EID"), "fieldname": "employee_name", "fieldtype": "Data", "width": 180},
		{"label": _("Payer QID"), "fieldname": "bank_short_name", "fieldtype": "Data", "width": 100},
		{"label": _("Payer Bank"), "fieldname": "iban", "fieldtype": "Data", "width": 100},
		{"label": _("Payer IBAN"), "fieldname": "salary_frequency", "fieldtype": "Data", "width": 150},
		{"label": _("Salary Month"), "fieldname": "working_days", "fieldtype": "Data", "width": 100},
		{"label": _("Total Salaries"), "fieldname": "net_salary", "fieldtype": "Currency", "width": 120},
		{"label": _("Basic Salary"), "fieldname": "basic_salary", "fieldtype": "Currency", "width": 120},
		{"label": _("Housing"), "fieldname": "housing_allowance", "fieldtype": "Currency", "width": 100},
		{"label": _("Food"), "fieldname": "food_allowance", "fieldtype": "Currency", "width": 100},
		{"label": _("Transport"), "fieldname": "transportation_allowance", "fieldtype": "Currency", "width": 100},
		{"label": _("OT"), "fieldname": "ot_allowance", "fieldtype": "Currency", "width": 100},
		{"label": _("Extra Hours"), "fieldname": "extra_hours", "fieldtype": "Float", "width": 100},
		{"label": _("Extra Income"), "fieldname": "extra_income", "fieldtype": "Currency", "width": 120},
		{"label": _("Deductions"), "fieldname": "total_deduction", "fieldtype": "Currency", "width": 100},
		{"label": _("Payment Type"), "fieldname": "payment_type", "fieldtype": "Data", "width": 120},
		{"label": _("Comments"), "fieldname": "comments", "fieldtype": "Data", "width": 200},
	]


@frappe.whitelist()
def download_wps_csv(filters=None):
	"""Download WPS report as CSV."""
	if isinstance(filters, str):
		filters = json.loads(filters)

	columns, data = execute(filters)
	wps_format = filters.get("wps_format", "V1 - Simple")

	# Build CSV content
	if wps_format == "V2 - Detailed":
		csv_columns = [
			"sno", "qid_no", "visa_id", "employee_name", "bank_short_name", "iban",
			"salary_frequency", "working_days", "net_salary", "basic_salary",
			"housing_allowance", "food_allowance", "transportation_allowance",
			"ot_allowance", "extra_hours", "extra_income", "total_deduction",
			"payment_type", "comments"
		]
	else:
		csv_columns = [
			"sno", "qid_no", "visa_id", "employee_name", "bank_short_name", "iban",
			"salary_frequency", "working_days", "net_salary", "basic_salary",
			"extra_hours", "extra_income", "total_deduction", "payment_type", "comments"
		]

	# Build CSV lines
	lines = []

	# Header row labels (row 1)
	if wps_format == "V2 - Detailed":
		header_labels = [
			"Employer EID", "File Creation Date", "File Creation Time", "Payer EID",
			"Payer QID", "Payer Bank Short Name", "Payer IBAN", "Salary Year and Month",
			"Total Salaries", "Total Records", "", "", "", "", "", "", "", "", ""
		]
	else:
		header_labels = [
			"Employer EID", "File Creation Date", "File Creation Time", "Payer EID",
			"Payer QID", "Payer Bank Short Name", "Payer IBAN", "Salary Year and Month",
			"Total Salaries", "Total Records", "", "", "", "", ""
		]
	lines.append(",".join(header_labels))

	# Data rows
	for row in data:
		row_values = []
		for col in csv_columns:
			value = row.get(col, "")
			# Escape commas in strings
			if isinstance(value, str) and "," in value:
				value = f'"{value}"'
			row_values.append(str(value) if value is not None else "")
		lines.append(",".join(row_values))

	csv_content = "\n".join(lines)

	# Generate filename
	settings = get_wps_settings()
	employer_eid = settings.get("employer_eid", "UNKNOWN")
	bank = settings.get("payer_bank_short_name", "BANK")
	today = datetime.today()
	filename = f"SIF_{employer_eid}_{bank}_{today.strftime('%Y%m%d')}_{today.strftime('%H%M')}.csv"

	# Set response
	frappe.local.response.filename = filename
	frappe.local.response.filecontent = csv_content
	frappe.local.response.type = "download"
