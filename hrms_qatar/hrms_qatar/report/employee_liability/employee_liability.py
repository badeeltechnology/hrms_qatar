# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import json
import frappe
from frappe import _
from frappe.utils import flt, getdate, today, date_diff


def execute(filters=None):
	filters = filters or {}
	columns = get_columns()

	data, summary_data = get_data(filters)
	message = get_summary_message(summary_data)
	chart = get_chart_data(summary_data)

	return columns, data, message, chart


def get_columns():
	"""Return report columns."""
	return [
		{
			"fieldname": "employee",
			"label": _("Employee ID"),
			"fieldtype": "Data",
			"width": 120,
		},
		{
			"fieldname": "employee_name",
			"label": _("Employee Name"),
			"fieldtype": "Data",
			"width": 250,
		},
		{
			"fieldname": "department",
			"label": _("Department"),
			"fieldtype": "Link",
			"options": "Department",
			"width": 170,
		},
		{
			"fieldname": "date_of_joining",
			"label": _("Date of Joining"),
			"fieldtype": "Date",
			"width": 120,
		},
		{
			"fieldname": "years_of_service",
			"label": _("Years of Service"),
			"fieldtype": "Float",
			"precision": 2,
			"width": 110,
		},
		{
			"fieldname": "vacation_days_entitled",
			"label": _("Remaining Days"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 120,
		},
		{
			"fieldname": "vacation_salary_amount",
			"label": _("Vacation Salary Liability"),
			"fieldtype": "Currency",
			"width": 170,
		},
		{
			"fieldname": "gratuity_amount",
			"label": _("Gratuity Amount"),
			"fieldtype": "Currency",
			"width": 160,
		},
		{
			"fieldname": "total_advances",
			"label": _("Advances Outstanding"),
			"fieldtype": "Currency",
			"width": 170,
		},
		{
			"fieldname": "total_liability",
			"label": _("Total Liability"),
			"fieldtype": "Currency",
			"width": 200,
		},
	]


def get_data(filters):
	"""Fetch employee data with liability calculations."""
	employee_filters = {"status": "Active"}

	if filters.get("company"):
		employee_filters["company"] = filters.get("company")

	if filters.get("department"):
		employee_filters["department"] = filters.get("department")

	if filters.get("employee"):
		employee_filters["name"] = filters.get("employee")

	employees = frappe.get_all(
		"Employee",
		filters=employee_filters,
		fields=[
			"name as employee",
			"employee_name",
			"department",
			"company",
			"date_of_joining",
			"relieving_date",
			"custom_gratuity_start_date",
		],
		order_by="employee_name",
	)

	data = []
	summary_data = {
		"total_employees": 0,
		"total_vacation_salary": 0,
		"total_gratuity": 0,
		"total_advances": 0,
		"total_liability": 0,
	}

	# Use as_of_date filter for calculation, default to today
	as_of_date = getdate(filters.get("as_of_date")) if filters.get("as_of_date") else getdate(today())

	for emp in employees:
		# Calculate total years of service from DOJ (for display and rule matching)
		total_service_years = 0
		if emp.date_of_joining:
			end_date = emp.relieving_date or as_of_date
			days_worked = date_diff(end_date, emp.date_of_joining)
			total_service_years = flt(days_worked / 365, 2)

		# Get vacation salary using utility function with as_of_date
		# This returns remaining vacation salary (after encashments)
		vacation_days, vacation_salary_amount = get_vacation_salary_for_report(emp.employee, as_of_date)

		# Calculate gratuity years from custom_gratuity_start_date if set, otherwise DOJ
		# - total_service_years (from DOJ): Used for rule/slab matching
		# - gratuity_years (from gratuity start date): Used for actual calculation
		has_settlement_date = bool(emp.custom_gratuity_start_date)
		gratuity_start_date = emp.custom_gratuity_start_date or emp.date_of_joining
		gratuity_years = 0
		if gratuity_start_date:
			end_date = emp.relieving_date or as_of_date
			if getdate(gratuity_start_date) < getdate(end_date):
				gratuity_days = date_diff(end_date, gratuity_start_date)
				gratuity_years = flt(gratuity_days / 365, 2)

		# Get gratuity amount:
		# - total_service_years for rule matching (which slab)
		# - gratuity_years for calculation (how many years to multiply)
		# - has_settlement_date: if True, skip minimum years check (already qualified)
		gratuity_amount = get_gratuity_amount(emp.employee, total_service_years, gratuity_years, emp.company, has_settlement_date)
		years_of_service = total_service_years

		# Get outstanding advances
		total_advances = get_outstanding_advances(emp.employee)

		# Calculate total liability (vacation salary + gratuity)
		# Liability is what company owes to employee (remaining, not yet encashed)
		total_liability = flt(vacation_salary_amount) + flt(gratuity_amount)

		# Update summary
		summary_data["total_employees"] += 1
		summary_data["total_vacation_salary"] += flt(vacation_salary_amount)
		summary_data["total_gratuity"] += flt(gratuity_amount)
		summary_data["total_advances"] += flt(total_advances)
		summary_data["total_liability"] += flt(total_liability)

		data.append({
			"employee": emp.employee,
			"employee_name": emp.employee_name,
			"department": emp.department,
			"date_of_joining": emp.date_of_joining,
			"years_of_service": years_of_service,
			"vacation_days_entitled": vacation_days,
			"vacation_salary_amount": vacation_salary_amount,
			"gratuity_amount": gratuity_amount,
			"total_advances": total_advances,
			"total_liability": total_liability,
		})

	# Sort by total liability descending
	data.sort(key=lambda x: x["total_liability"] or 0, reverse=True)

	# Add total row
	if data:
		data.append({
			"employee": "",
			"employee_name": "<b>Total</b>",
			"department": "",
			"date_of_joining": None,
			"years_of_service": None,
			"vacation_days_entitled": None,
			"vacation_salary_amount": summary_data["total_vacation_salary"],
			"gratuity_amount": summary_data["total_gratuity"],
			"total_advances": summary_data["total_advances"],
			"total_liability": summary_data["total_liability"],
			"is_total_row": True,
		})

	return data, summary_data


def get_vacation_salary_for_report(employee, calculation_date=None):
	"""
	Get vacation salary details for report using shared utility.
	Returns (remaining_days, remaining_vacation_salary) - the actual liability.

	The remaining amount excludes days already encashed through
	submitted Vacation Salary records.
	"""
	try:
		from hrms_qatar.hrms_qatar.utils.vacation_salary import calculate_vacation_salary

		result = calculate_vacation_salary(employee, calculation_date)
		if result:
			# Return remaining days and remaining salary (liability)
			# Not the full entitlement, only what hasn't been encashed yet
			return result.get("remaining_days", 0), result.get("remaining_vacation_salary", 0)
	except Exception as e:
		frappe.log_error(f"Error calculating vacation salary for {employee}: {str(e)}")

	return 0, 0


def get_gratuity_amount(employee, total_service_years, gratuity_years, company, skip_minimum_check=False):
	"""
	Calculate gratuity amount based on Qatar Labor Law or configured rules.

	Args:
		employee: Employee ID
		total_service_years: Years from DOJ - used for rule/slab matching and eligibility
		gratuity_years: Years from gratuity start date - used for actual calculation
		company: Company name
		skip_minimum_check: If True, skip minimum years eligibility check (for employees with prior settlement)

	Qatar Labor Law (simplified):
	- Less than 1 year: No gratuity
	- 1-5 years: 3 weeks basic salary per year
	- More than 5 years: 4 weeks basic salary per year (for years after 5)
	"""
	gratuity_amount = 0

	try:
		# First check if there's an existing Gratuity document for this employee
		existing_gratuity = frappe.db.get_value(
			"Gratuity",
			{
				"employee": employee,
				"docstatus": ["!=", 2]  # Not cancelled
			},
			"amount"
		)

		if existing_gratuity:
			return flt(existing_gratuity)

		# Check if there's a Gratuity Rule configured
		gratuity_rule = frappe.db.get_value("Gratuity Rule", {}, "name")

		# Check eligibility based on minimum_year_for_gratuity (only if no prior settlement)
		if not skip_minimum_check:
			minimum_years = 1  # Default
			if gratuity_rule:
				minimum_years = flt(frappe.db.get_value("Gratuity Rule", gratuity_rule, "minimum_year_for_gratuity")) or 1

			if total_service_years < minimum_years:
				return 0

		# Need at least some time to calculate
		if gratuity_years <= 0:
			return 0

		# Get basic salary for calculation
		basic_salary = get_basic_salary(employee)

		if not basic_salary:
			return 0

		if gratuity_rule:
			# Use the configured gratuity rule
			gratuity_amount = calculate_gratuity_from_rule(
				employee, total_service_years, gratuity_years, gratuity_rule
			)
		else:
			# Use Qatar Labor Law default calculation
			# - total_service_years: determines which rate/slab applies
			# - gratuity_years: actual years to calculate for
			weekly_salary = basic_salary / 4  # Approximate weekly from monthly

			if total_service_years <= 5:
				# Employee is in 0-5 years slab: 3 weeks per year
				gratuity_amount = weekly_salary * 3 * gratuity_years
			else:
				# Employee is in 5+ years slab: 4 weeks per year (higher rate for all years)
				gratuity_amount = weekly_salary * 4 * gratuity_years

	except Exception as e:
		frappe.log_error(f"Error calculating gratuity for {employee}: {str(e)}")

	return flt(gratuity_amount, 2)


def calculate_gratuity_from_rule(employee, total_service_years, gratuity_years, gratuity_rule):
	"""
	Calculate gratuity using configured gratuity rule.

	Args:
		employee: Employee ID
		total_service_years: Years from DOJ - used for slab matching
		gratuity_years: Years from gratuity start date - used for calculation
		gratuity_rule: Gratuity Rule document name
	"""
	try:
		rule = frappe.get_doc("Gratuity Rule", gratuity_rule)

		# Get applicable earnings component amount
		total_component_amount = 0
		applicable_components = [d.salary_component for d in rule.applicable_earnings_component]

		# Get from last salary slip
		last_slip = frappe.db.get_value(
			"Salary Slip",
			{"employee": employee, "docstatus": 1},
			"name",
			order_by="start_date desc"
		)

		if last_slip:
			earnings = frappe.get_all(
				"Salary Detail",
				filters={"parent": last_slip, "parentfield": "earnings"},
				fields=["salary_component", "amount"]
			)
			for earning in earnings:
				if earning.salary_component in applicable_components:
					total_component_amount += flt(earning.amount)

		if not total_component_amount:
			# Fallback: Calculate based on component formula or use basic/30
			base_salary = get_basic_salary(employee)
			if base_salary:
				# Check if component has formula (like base/30 for End of Service)
				for comp_name in applicable_components:
					comp = frappe.db.get_value(
						"Salary Component",
						comp_name,
						["amount_based_on_formula", "formula"],
						as_dict=True
					)
					if comp and comp.amount_based_on_formula and comp.formula:
						# Evaluate formula with base
						try:
							total_component_amount = frappe.safe_eval(
								comp.formula,
								None,
								{"base": base_salary, "flt": flt}
							)
						except Exception:
							total_component_amount = base_salary / 30
					else:
						total_component_amount = base_salary / 30
					break

		if not total_component_amount:
			return 0

		# Apply gratuity slabs
		# Use total_service_years for slab matching, gratuity_years for calculation
		gratuity_amount = 0
		slabs = rule.gratuity_rule_slabs or []

		if rule.calculate_gratuity_amount_based_on == "Current Slab":
			# Find applicable slab based on total_service_years and apply to gratuity_years
			for slab in slabs:
				from_year = flt(slab.from_year)
				to_year = flt(slab.to_year)
				if from_year <= total_service_years <= to_year:
					# Use gratuity_years for calculation, but rate from matched slab
					gratuity_amount = total_component_amount * gratuity_years * flt(slab.fraction_of_applicable_earnings)
					break
		else:
			# Sum of all previous slabs - use total_service_years for slab matching
			# but calculate proportionally for gratuity_years
			for slab in slabs:
				from_year = flt(slab.from_year)
				to_year = flt(slab.to_year)
				if total_service_years >= from_year:
					years_in_slab = min(total_service_years, to_year) - from_year
					if years_in_slab > 0:
						# Scale the years_in_slab proportionally to gratuity_years
						proportion = gratuity_years / total_service_years if total_service_years > 0 else 0
						gratuity_amount += total_component_amount * (years_in_slab * proportion) * flt(slab.fraction_of_applicable_earnings)

		return gratuity_amount

	except Exception as e:
		frappe.log_error(f"Error calculating gratuity from rule: {str(e)}")
		return 0


def get_basic_salary(employee):
	"""Get basic salary for employee from salary structure assignment."""
	basic_salary = 0

	try:
		# Get from Salary Structure Assignment
		assignment = frappe.db.get_value(
			"Salary Structure Assignment",
			{
				"employee": employee,
				"docstatus": 1,
			},
			fieldname=["salary_structure", "base"],
			order_by="from_date desc",
			as_dict=True
		)

		if assignment and assignment.base:
			basic_salary = flt(assignment.base)
		elif assignment and assignment.salary_structure:
			# Try to get Basic Salary component from structure
			basic = frappe.db.get_value(
				"Salary Detail",
				{
					"parent": assignment.salary_structure,
					"parentfield": "earnings",
					"salary_component": ["like", "%Basic%"]
				},
				"amount"
			)
			if basic:
				basic_salary = flt(basic)

	except Exception as e:
		frappe.log_error(f"Error getting basic salary for {employee}: {str(e)}")

	return basic_salary


def get_outstanding_advances(employee):
	"""Get total outstanding advances for employee."""
	outstanding = 0

	try:
		# Check if Employee Advance doctype exists
		if frappe.db.exists("DocType", "Employee Advance"):
			advances = frappe.get_all(
				"Employee Advance",
				filters={
					"employee": employee,
					"docstatus": 1,
					"status": ["not in", ["Cancelled", "Returned", "Claimed"]]
				},
				fields=["advance_amount", "paid_amount", "claimed_amount", "return_amount"]
			)

			for adv in advances:
				# Outstanding = Paid - Claimed - Returned
				paid = flt(adv.paid_amount) or flt(adv.advance_amount)
				claimed = flt(adv.claimed_amount)
				returned = flt(adv.return_amount)
				outstanding += max(0, paid - claimed - returned)

	except Exception as e:
		frappe.log_error(f"Error getting advances for {employee}: {str(e)}")

	return flt(outstanding, 2)


def get_summary_message(summary_data):
	"""Generate HTML summary cards."""
	return f"""
	<div style="display: flex; gap: 15px; margin-bottom: 20px; flex-wrap: wrap;">
		<div style="background: #1976d2; color: white; padding: 15px 25px; border-radius: 8px; min-width: 140px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['total_employees']}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Total Employees</div>
		</div>
		<div style="background: #00897b; color: white; padding: 15px 25px; border-radius: 8px; min-width: 140px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 22px; font-weight: bold;">{frappe.format_value(summary_data.get('total_vacation_salary', 0), {"fieldtype": "Currency"})}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Vacation Salary</div>
		</div>
		<div style="background: #7b1fa2; color: white; padding: 15px 25px; border-radius: 8px; min-width: 140px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 22px; font-weight: bold;">{frappe.format_value(summary_data['total_gratuity'], {"fieldtype": "Currency"})}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Gratuity</div>
		</div>
		<div style="background: #f57c00; color: white; padding: 15px 25px; border-radius: 8px; min-width: 140px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 22px; font-weight: bold;">{frappe.format_value(summary_data['total_advances'], {"fieldtype": "Currency"})}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Advances Outstanding</div>
		</div>
		<div style="background: #c62828; color: white; padding: 15px 25px; border-radius: 8px; min-width: 160px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 22px; font-weight: bold;">{frappe.format_value(summary_data['total_liability'], {"fieldtype": "Currency"})}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Total Liability</div>
		</div>
	</div>
	"""


def get_chart_data(summary_data):
	"""Return bar chart data for liability breakdown."""
	return {
		"data": {
			"labels": ["Vacation Salary", "Gratuity", "Advances"],
			"datasets": [
				{
					"name": "Amount",
					"values": [
						summary_data.get("total_vacation_salary", 0),
						summary_data["total_gratuity"],
						summary_data["total_advances"],
					]
				}
			],
		},
		"type": "bar",
		"colors": ["#00897b", "#7b1fa2", "#f57c00"],
		"height": 280,
	}


@frappe.whitelist()
def get_print_html(filters=None):
	"""Generate HTML for printing."""
	if isinstance(filters, str):
		filters = json.loads(filters)

	columns, data, message, chart = execute(filters)

	# Get employee details
	employee = None
	if filters.get("employee"):
		employee = frappe.get_doc("Employee", filters.get("employee"))

	html = get_liability_html(filters, data, employee)
	return html


@frappe.whitelist()
def download_pdf(filters=None):
	"""Generate and download PDF."""
	if isinstance(filters, str):
		filters = json.loads(filters)

	html = get_print_html(filters)

	# Generate PDF
	pdf = frappe.utils.pdf.get_pdf(html)

	# Set response headers
	employee_id = filters.get("employee", "All")
	filename = f"Employee_Liability_{employee_id}.pdf"

	frappe.local.response.filename = filename
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"


def get_liability_html(filters, data, employee=None):
	"""Generate simple HTML content for PDF/Print."""
	company = filters.get("company", "")
	row = data[0] if data else {}
	net_liability = flt(row.get("total_liability", 0)) - flt(row.get("total_advances", 0))

	# Pre-format values
	today_formatted = frappe.format(today(), {"fieldtype": "Date"})
	doj_formatted = frappe.format(row.get("date_of_joining"), {"fieldtype": "Date"}) if row.get("date_of_joining") else "-"
	vacation_salary_fmt = frappe.format_value(row.get("vacation_salary_amount", 0), {"fieldtype": "Currency"})
	gratuity_fmt = frappe.format_value(row.get("gratuity_amount", 0), {"fieldtype": "Currency"})
	total_liability_fmt = frappe.format_value(row.get("total_liability", 0), {"fieldtype": "Currency"})
	advances_fmt = frappe.format_value(row.get("total_advances", 0), {"fieldtype": "Currency"})
	net_liability_fmt = frappe.format_value(net_liability, {"fieldtype": "Currency"})
	vacation_days = flt(row.get("vacation_days_entitled", 0), 1)
	years_of_service = flt(row.get("years_of_service", 0), 2)

	html = f"""
<!DOCTYPE html>
<html>
<head>
	<meta charset="utf-8">
	<title>Employee Liability</title>
	<style>
		body {{ font-family: Arial, sans-serif; font-size: 12px; padding: 20px; }}
		.header {{ text-align: center; margin-bottom: 20px; }}
		.header h2 {{ margin: 0 0 5px 0; }}
		.header p {{ margin: 0; color: #666; font-size: 11px; }}
		table {{ width: 100%; border-collapse: collapse; margin-top: 15px; }}
		th, td {{ padding: 8px 10px; text-align: left; border: 1px solid #ddd; }}
		th {{ background: #f5f5f5; }}
		.text-right {{ text-align: right; }}
		.total {{ font-weight: bold; background: #f0f0f0; }}
		.signature {{ margin-top: 60px; display: flex; justify-content: space-between; }}
		.sign-box {{ text-align: center; width: 200px; }}
		.sign-line {{ border-top: 1px solid #333; padding-top: 5px; margin-top: 40px; }}
	</style>
</head>
<body>
	<div class="header">
		<h2>{company}</h2>
		<h3>Employee Liability Statement</h3>
		<p>Date: {today_formatted}</p>
	</div>

	<table>
		<tr><th>Employee ID</th><td>{row.get("employee", "-")}</td></tr>
		<tr><th>Employee Name</th><td>{row.get("employee_name", "-")}</td></tr>
		<tr><th>Department</th><td>{row.get("department") or "-"}</td></tr>
		<tr><th>Date of Joining</th><td>{doj_formatted}</td></tr>
		<tr><th>Years of Service</th><td>{years_of_service}</td></tr>
	</table>

	<table style="margin-top: 20px;">
		<tr>
			<th>Description</th>
			<th class="text-right">Amount</th>
		</tr>
		<tr>
			<td>Vacation Salary ({vacation_days} days)</td>
			<td class="text-right">{vacation_salary_fmt}</td>
		</tr>
		<tr>
			<td>Gratuity</td>
			<td class="text-right">{gratuity_fmt}</td>
		</tr>
		<tr class="total">
			<td>Total Liability</td>
			<td class="text-right">{total_liability_fmt}</td>
		</tr>
		<tr>
			<td>Less: Advances Outstanding</td>
			<td class="text-right">{advances_fmt}</td>
		</tr>
		<tr class="total">
			<td>Net Payable</td>
			<td class="text-right">{net_liability_fmt}</td>
		</tr>
	</table>

	<div class="signature">
		<div class="sign-box"><div class="sign-line">Prepared By</div></div>
		<div class="sign-box"><div class="sign-line">Authorized Signature</div></div>
	</div>
</body>
</html>
"""
	return html
