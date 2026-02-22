# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import json
import frappe
from frappe import _
from frappe.utils import flt, getdate, today, date_diff


def execute(filters=None):
	filters = filters or {}
	columns = get_columns()

	# Get configured leave types once
	leave_types = get_liability_leave_types()

	data, summary_data = get_data(filters, leave_types)
	message = get_summary_message(summary_data, leave_types)
	chart = get_chart_data(summary_data)

	return columns, data, message, chart


def get_liability_leave_types():
	"""Get leave types from HRMS Qatar Settings."""
	try:
		settings = frappe.get_single("HRMS Qatar Settings")
		if settings.liability_leave_types:
			return [d.leave_type for d in settings.liability_leave_types]
	except Exception:
		pass

	# Fallback to all encashable leave types
	encashable = frappe.get_all(
		"Leave Type",
		filters={"allow_encashment": 1},
		pluck="name"
	)

	return encashable or ["Annual Leave"]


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
			"fieldname": "leave_balance",
			"label": _("Leave Balance (Days)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 140,
		},
		{
			"fieldname": "leave_salary_amount",
			"label": _("Leave Salary Amount"),
			"fieldtype": "Currency",
			"width": 160,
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


def get_data(filters, leave_types=None):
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
		],
		order_by="employee_name",
	)

	if leave_types is None:
		leave_types = get_liability_leave_types()

	data = []
	summary_data = {
		"total_employees": 0,
		"total_leave_salary": 0,
		"total_gratuity": 0,
		"total_advances": 0,
		"total_liability": 0,
	}

	today_date = getdate(today())

	for emp in employees:
		# Calculate years of service
		years_of_service = 0
		if emp.date_of_joining:
			end_date = emp.relieving_date or today_date
			days_worked = date_diff(end_date, emp.date_of_joining)
			years_of_service = flt(days_worked / 365, 2)

		# Get leave balance and salary amount
		leave_balance, leave_salary_amount = get_leave_balance_and_salary(
			emp.employee, emp.company, leave_types
		)

		# Get gratuity amount
		gratuity_amount = get_gratuity_amount(emp.employee, years_of_service, emp.company)

		# Get outstanding advances
		total_advances = get_outstanding_advances(emp.employee)

		# Calculate total liability (leave salary + gratuity - advances owed back)
		# Liability is what company owes to employee
		total_liability = flt(leave_salary_amount) + flt(gratuity_amount)

		# Update summary
		summary_data["total_employees"] += 1
		summary_data["total_leave_salary"] += flt(leave_salary_amount)
		summary_data["total_gratuity"] += flt(gratuity_amount)
		summary_data["total_advances"] += flt(total_advances)
		summary_data["total_liability"] += flt(total_liability)

		data.append({
			"employee": emp.employee,
			"employee_name": emp.employee_name,
			"department": emp.department,
			"date_of_joining": emp.date_of_joining,
			"years_of_service": years_of_service,
			"leave_balance": leave_balance,
			"leave_salary_amount": leave_salary_amount,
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
			"leave_balance": None,
			"leave_salary_amount": summary_data["total_leave_salary"],
			"gratuity_amount": summary_data["total_gratuity"],
			"total_advances": summary_data["total_advances"],
			"total_liability": summary_data["total_liability"],
			"is_total_row": True,
		})

	return data, summary_data


def get_leave_balance_and_salary(employee, company, leave_types=None):
	"""
	Get total leave balance and calculate leave salary amount.
	Uses the same calculation method as Leave Encashment.
	Returns (total_balance, leave_salary_amount)
	"""
	total_balance = 0
	leave_salary_amount = 0

	try:
		if leave_types is None:
			leave_types = get_liability_leave_types()

		# Get per day encashment rate from salary structure assignment
		per_day_rate = get_leave_encashment_rate(employee)

		# Import the same function used in Leave Encashment
		from hrms.hr.doctype.leave_application.leave_application import get_leaves_for_period

		today_date = getdate(today())

		for leave_type in leave_types:
			try:
				# Get leave allocation (same as Leave Encashment)
				allocation = get_leave_allocation(employee, leave_type, today_date)
				if allocation:
					# Calculate balance same as Leave Encashment
					balance = (
						flt(allocation.total_leaves_allocated)
						- flt(allocation.carry_forwarded_leaves_count)
						# get_leaves_for_period returns -ve for leaves taken
						+ get_leaves_for_period(
							employee, leave_type, allocation.from_date, today_date
						)
					)
					if balance > 0:
						total_balance += flt(balance)
			except Exception:
				# Leave type may not have allocation for this employee
				pass

		# Calculate leave salary amount
		if total_balance > 0 and per_day_rate > 0:
			leave_salary_amount = flt(total_balance * per_day_rate, 2)

	except Exception as e:
		frappe.log_error(f"Error calculating leave balance for {employee}: {str(e)}")

	return total_balance, leave_salary_amount


def get_leave_allocation(employee, leave_type, date):
	"""Get active leave allocation for employee and leave type."""
	LeaveAllocation = frappe.qb.DocType("Leave Allocation")
	allocation = (
		frappe.qb.from_(LeaveAllocation)
		.select(
			LeaveAllocation.name,
			LeaveAllocation.from_date,
			LeaveAllocation.to_date,
			LeaveAllocation.total_leaves_allocated,
			LeaveAllocation.carry_forwarded_leaves_count,
		)
		.where(
			((LeaveAllocation.from_date <= date) & (date <= LeaveAllocation.to_date))
			& (LeaveAllocation.docstatus == 1)
			& (LeaveAllocation.leave_type == leave_type)
			& (LeaveAllocation.employee == employee)
		)
	).run(as_dict=True)

	return allocation[0] if allocation else None


def get_leave_encashment_rate(employee):
	"""Get leave encashment per day rate from salary structure assignment."""
	per_day_rate = 0

	try:
		# First try to get from Salary Structure Assignment
		assignment = frappe.db.get_value(
			"Salary Structure Assignment",
			{
				"employee": employee,
				"docstatus": 1,
			},
			fieldname=["salary_structure", "leave_encashment_amount_per_day", "base"],
			order_by="from_date desc",
			as_dict=True
		)

		if assignment:
			if assignment.leave_encashment_amount_per_day:
				per_day_rate = flt(assignment.leave_encashment_amount_per_day)
			elif assignment.salary_structure:
				# Try to get from Salary Structure
				per_day_rate = flt(frappe.db.get_value(
					"Salary Structure",
					assignment.salary_structure,
					"leave_encashment_amount_per_day"
				))

			# If still no rate, calculate from base salary (basic/30 days)
			if not per_day_rate and assignment.base:
				per_day_rate = flt(assignment.base / 30, 2)

	except Exception as e:
		frappe.log_error(f"Error getting encashment rate for {employee}: {str(e)}")

	return per_day_rate


def get_gratuity_amount(employee, years_of_service, company):
	"""
	Calculate gratuity amount based on Qatar Labor Law or configured rules.

	Qatar Labor Law (simplified):
	- Less than 1 year: No gratuity
	- 1-5 years: 3 weeks basic salary per year
	- More than 5 years: 4 weeks basic salary per year (for years after 5)
	"""
	gratuity_amount = 0

	if years_of_service < 1:
		return 0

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

		# Get basic salary for calculation
		basic_salary = get_basic_salary(employee)

		if not basic_salary:
			return 0

		# Check if there's a Gratuity Rule configured
		gratuity_rule = frappe.db.get_value("Gratuity Rule", {}, "name")

		if gratuity_rule:
			# Use the configured gratuity rule
			gratuity_amount = calculate_gratuity_from_rule(
				employee, years_of_service, gratuity_rule
			)
		else:
			# Use Qatar Labor Law default calculation
			weekly_salary = basic_salary / 4  # Approximate weekly from monthly

			if years_of_service <= 5:
				# 3 weeks per year for first 5 years
				gratuity_amount = weekly_salary * 3 * years_of_service
			else:
				# 3 weeks per year for first 5 years + 4 weeks per year after
				first_5_years = weekly_salary * 3 * 5
				remaining_years = years_of_service - 5
				after_5_years = weekly_salary * 4 * remaining_years
				gratuity_amount = first_5_years + after_5_years

	except Exception as e:
		frappe.log_error(f"Error calculating gratuity for {employee}: {str(e)}")

	return flt(gratuity_amount, 2)


def calculate_gratuity_from_rule(employee, years_of_service, gratuity_rule):
	"""Calculate gratuity using configured gratuity rule."""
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
		gratuity_amount = 0
		slabs = rule.gratuity_rule_slabs or []

		if rule.calculate_gratuity_amount_based_on == "Current Slab":
			# Find applicable slab and apply
			for slab in slabs:
				from_year = flt(slab.from_year)
				to_year = flt(slab.to_year)
				if from_year <= years_of_service <= to_year:
					gratuity_amount = total_component_amount * years_of_service * flt(slab.fraction_of_applicable_earnings)
					break
		else:
			# Sum of all previous slabs
			for slab in slabs:
				from_year = flt(slab.from_year)
				to_year = flt(slab.to_year)
				if years_of_service >= from_year:
					years_in_slab = min(years_of_service, to_year) - from_year
					if years_in_slab > 0:
						gratuity_amount += total_component_amount * years_in_slab * flt(slab.fraction_of_applicable_earnings)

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


def get_summary_message(summary_data, leave_types=None):
	"""Generate HTML summary cards."""
	leave_types_str = ", ".join(leave_types) if leave_types else "All Encashable"

	return f"""
	<div style="margin-bottom: 10px; font-size: 12px; color: #666;">
		<strong>Leave Types:</strong> {leave_types_str}
	</div>
	<div style="display: flex; gap: 15px; margin-bottom: 20px; flex-wrap: wrap;">
		<div style="background: #1976d2; color: white; padding: 15px 25px; border-radius: 8px; min-width: 140px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 28px; font-weight: bold;">{summary_data['total_employees']}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Total Employees</div>
		</div>
		<div style="background: #388e3c; color: white; padding: 15px 25px; border-radius: 8px; min-width: 140px; text-align: center; box-shadow: 0 2px 4px rgba(0,0,0,0.1);">
			<div style="font-size: 22px; font-weight: bold;">{frappe.format_value(summary_data['total_leave_salary'], {"fieldtype": "Currency"})}</div>
			<div style="font-size: 11px; text-transform: uppercase; letter-spacing: 1px;">Leave Salary</div>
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
			"labels": ["Leave Salary", "Gratuity", "Advances"],
			"datasets": [
				{
					"name": "Amount",
					"values": [
						summary_data["total_leave_salary"],
						summary_data["total_gratuity"],
						summary_data["total_advances"],
					]
				}
			],
		},
		"type": "bar",
		"colors": ["#388e3c", "#7b1fa2", "#f57c00"],
		"height": 280,
	}


@frappe.whitelist()
def get_print_html(filters=None):
	"""Generate HTML for printing."""
	if isinstance(filters, str):
		filters = json.loads(filters)

	leave_types = get_liability_leave_types()
	columns, data, message, chart = execute(filters)

	# Get employee details
	employee = None
	if filters.get("employee"):
		employee = frappe.get_doc("Employee", filters.get("employee"))

	html = get_liability_html(filters, data, employee, leave_types)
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


def get_liability_html(filters, data, employee=None, leave_types=None):
	"""Generate simple HTML content for PDF/Print."""
	company = filters.get("company", "")
	row = data[0] if data else {}
	net_liability = flt(row.get("total_liability", 0)) - flt(row.get("total_advances", 0))

	# Pre-format values
	today_formatted = frappe.format(today(), {"fieldtype": "Date"})
	doj_formatted = frappe.format(row.get("date_of_joining"), {"fieldtype": "Date"}) if row.get("date_of_joining") else "-"
	leave_salary_fmt = frappe.format_value(row.get("leave_salary_amount", 0), {"fieldtype": "Currency"})
	gratuity_fmt = frappe.format_value(row.get("gratuity_amount", 0), {"fieldtype": "Currency"})
	total_liability_fmt = frappe.format_value(row.get("total_liability", 0), {"fieldtype": "Currency"})
	advances_fmt = frappe.format_value(row.get("total_advances", 0), {"fieldtype": "Currency"})
	net_liability_fmt = frappe.format_value(net_liability, {"fieldtype": "Currency"})
	leave_balance = flt(row.get("leave_balance", 0), 1)
	years_of_service = flt(row.get("years_of_service", 0), 2)
	leave_types_str = ", ".join(leave_types) if leave_types else "All Encashable"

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
			<td>Leave Balance - {leave_types_str} ({leave_balance} days)</td>
			<td class="text-right">{leave_salary_fmt}</td>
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
