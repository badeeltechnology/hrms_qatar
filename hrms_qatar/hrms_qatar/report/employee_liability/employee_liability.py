# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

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
			"fieldtype": "Link",
			"options": "Employee",
			"width": 120,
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
			"fieldname": "date_of_joining",
			"label": _("Date of Joining"),
			"fieldtype": "Date",
			"width": 110,
		},
		{
			"fieldname": "years_of_service",
			"label": _("Years of Service"),
			"fieldtype": "Float",
			"precision": 2,
			"width": 100,
		},
		{
			"fieldname": "leave_balance",
			"label": _("Leave Balance (Days)"),
			"fieldtype": "Float",
			"precision": 1,
			"width": 130,
		},
		{
			"fieldname": "leave_salary_amount",
			"label": _("Leave Salary Amount"),
			"fieldtype": "Currency",
			"width": 140,
		},
		{
			"fieldname": "gratuity_amount",
			"label": _("Gratuity Amount"),
			"fieldtype": "Currency",
			"width": 130,
		},
		{
			"fieldname": "total_advances",
			"label": _("Advances Outstanding"),
			"fieldtype": "Currency",
			"width": 150,
		},
		{
			"fieldname": "total_liability",
			"label": _("Total Liability"),
			"fieldtype": "Currency",
			"width": 140,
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
		],
		order_by="employee_name",
	)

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
			emp.employee, emp.company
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

	return data, summary_data


def get_leave_balance_and_salary(employee, company):
	"""
	Get total leave balance and calculate leave salary amount.
	Returns (total_balance, leave_salary_amount)
	"""
	total_balance = 0
	leave_salary_amount = 0

	try:
		# Get leave types that are encashable
		encashable_leave_types = frappe.get_all(
			"Leave Type",
			filters={"allow_encashment": 1},
			pluck="name"
		)

		if not encashable_leave_types:
			# Fallback to Annual Leave if no encashable types defined
			encashable_leave_types = ["Annual Leave"]

		# Get per day encashment rate from salary structure assignment
		per_day_rate = get_leave_encashment_rate(employee)

		# Get leave balance for each encashable leave type
		from hrms.hr.doctype.leave_application.leave_application import get_leave_balance_on

		today_date = today()
		for leave_type in encashable_leave_types:
			try:
				balance = get_leave_balance_on(
					employee,
					leave_type,
					today_date,
					consider_all_leaves_in_the_past_leaves_allocation=True
				)
				if balance and balance > 0:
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
		gratuity_rule = frappe.db.get_value(
			"Gratuity Rule",
			{"is_default": 1},
			"name"
		)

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

		# Get applicable earnings (usually basic salary components)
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
			# Fallback to basic salary
			total_component_amount = get_basic_salary(employee)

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


def get_summary_message(summary_data):
	"""Generate HTML summary cards."""
	return f"""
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
