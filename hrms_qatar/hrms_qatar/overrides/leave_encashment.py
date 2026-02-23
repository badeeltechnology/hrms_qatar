# Copyright (c) 2024, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import date_diff, flt, getdate

from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import (
	get_assigned_salary_structure,
)


def set_encashment_days(doc, method=None):
	"""
	Calculate pro-rated encashment_days based on period worked.

	Calculates earned leaves from last rejoining date (or DOJ) to encashment_date.
	"""
	if not doc.employee or not doc.leave_type or not doc.encashment_date:
		frappe.msgprint(f"set_encashment_days: Missing required fields - employee={doc.employee}, leave_type={doc.leave_type}, encashment_date={doc.encashment_date}", alert=True)
		return

	# Get start date: last rejoining > opening_last_rejoining_date > date_of_joining
	start_date = get_encashment_start_date(doc.employee)
	if not start_date:
		frappe.msgprint(f"set_encashment_days: No start_date found for employee {doc.employee}", alert=True)
		return

	encashment_date = getdate(doc.encashment_date)
	start_date = getdate(start_date)

	# Don't calculate if start_date is after encashment_date
	if start_date >= encashment_date:
		frappe.msgprint(f"set_encashment_days: start_date ({start_date}) >= encashment_date ({encashment_date})", alert=True)
		return

	# Get annual allocation from Leave Policy
	annual_allocation = get_annual_allocation(doc.employee, doc.leave_type, encashment_date)
	if not annual_allocation:
		frappe.msgprint(f"set_encashment_days: No annual_allocation found for {doc.leave_type}", alert=True)
		return

	# Calculate pro-rated encashment days
	days_worked = date_diff(encashment_date, start_date)
	encashment_days = (days_worked / 360) * flt(annual_allocation)

	# Round to 1 decimal place
	encashment_days = flt(encashment_days, 1)

	# Note: We use the pro-rated calculation directly without capping at actual_encashable_days
	# This allows encashment based on service entitlement rather than system leave balance
	doc.encashment_days = encashment_days

	# Store calculation details for display
	doc.custom_calculation_start_date = start_date
	doc.custom_days_worked = days_worked
	doc.custom_annual_allocation = flt(annual_allocation, 1)
	doc.custom_calculation_formula = (
		f"({days_worked} / 360) × {flt(annual_allocation, 1)} = {flt((days_worked / 360) * flt(annual_allocation), 1)}"
	)

	frappe.msgprint(
		f"Encashment Days Calculated: {encashment_days} (from {start_date} to {doc.encashment_date}, {days_worked} days worked)",
		alert=True,
		indicator="green"
	)


def get_encashment_start_date(employee):
	"""
	Get the start date for encashment calculation.

	Priority:
	1. Last actual_rejoining_date from Employee Rejoining
	2. opening_last_rejoining_date from Employee
	3. date_of_joining from Employee
	"""
	from hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining import (
		get_last_rejoining_date,
	)

	# This function already checks Employee Rejoining and falls back to opening_last_rejoining_date
	last_rejoining = get_last_rejoining_date(employee)
	if last_rejoining:
		return last_rejoining

	# Final fallback to date_of_joining
	return frappe.db.get_value("Employee", employee, "date_of_joining")


def get_annual_allocation(employee, leave_type, date):
	"""
	Get annual allocation for the leave type from Leave Policy.
	"""
	# Find active Leave Policy Assignment
	leave_policy = frappe.db.get_value(
		"Leave Policy Assignment",
		filters={
			"employee": employee,
			"docstatus": 1,
			"effective_from": ["<=", date],
		},
		fieldname="leave_policy",
		order_by="effective_from desc",
	)

	if not leave_policy:
		return None

	# Get annual allocation from Leave Policy Detail
	return frappe.db.get_value(
		"Leave Policy Detail",
		filters={
			"parent": leave_policy,
			"leave_type": leave_type,
		},
		fieldname="annual_allocation",
	)


def set_encashment_amount(doc, method=None):
	"""
	Override set_encashment_amount to support formula-based calculation.

	This hook is called during validate to calculate encashment amount
	using either a fixed rate or a formula (e.g., base / 30).

	Note: pay_via_payment_entry only controls payment method (GL entries vs Additional Salary),
	not the encashment amount calculation.
	"""
	if not hasattr(doc, "_salary_structure") or not doc._salary_structure:
		doc._salary_structure = get_assigned_salary_structure(doc.employee, doc.encashment_date)
		if not doc._salary_structure:
			return

	salary_structure = frappe.get_cached_doc("Salary Structure", doc._salary_structure)

	# Check if formula-based calculation is enabled
	if (
		salary_structure.get("custom_leave_encashment_based_on_formula")
		and salary_structure.get("custom_leave_encashment_formula")
	):
		per_day_encashment = evaluate_encashment_formula(
			doc.employee,
			doc._salary_structure,
			doc.encashment_date,
			salary_structure.custom_leave_encashment_formula
		)
	else:
		# Fallback to existing fixed amount logic
		per_day_encashment = frappe.get_value(
			"Salary Structure Assignment",
			filters={
				"employee": doc.employee,
				"salary_structure": doc._salary_structure,
				"docstatus": 1,
				"from_date": ["<=", doc.encashment_date],
			},
			fieldname=["leave_encashment_amount_per_day"],
			order_by="from_date desc",
		)

		if not per_day_encashment:
			per_day_encashment = frappe.db.get_value(
				"Salary Structure",
				doc._salary_structure,
				"leave_encashment_amount_per_day",
			)

	per_day_encashment = flt(per_day_encashment) or 0
	doc.custom_encashment_rate_per_day = per_day_encashment
	doc.encashment_amount = doc.encashment_days * per_day_encashment if per_day_encashment > 0 else 0

	# Update status since we modified encashment_amount after standard set_status() ran
	doc.set_status()


def on_submit_set_status(doc, method=None):
	"""
	Set correct status after submit.

	When pay_via_payment_entry is enabled, status should be 'Unpaid' until payment is made.
	"""
	doc.set_status(update=True)


def evaluate_encashment_formula(employee, salary_structure, encashment_date, formula):
	"""
	Evaluate the leave encashment formula with available variables.

	Available variables:
	- base: Base salary from Salary Structure Assignment
	- variable: Variable salary from Salary Structure Assignment
	- Employee fields: All employee document fields
	- Salary Component abbreviations: e.g., BS for Basic Salary
	"""
	data = get_data_for_eval(employee, salary_structure, encashment_date)

	whitelisted_globals = {
		"int": int,
		"float": float,
		"round": round,
		"flt": flt,
	}

	try:
		result = frappe.safe_eval(formula, whitelisted_globals, data)
		return flt(result)
	except Exception as e:
		frappe.log_error(
			f"Error evaluating leave encashment formula: {formula}\nError: {str(e)}",
			"Leave Encashment Formula Error"
		)
		frappe.throw(
			frappe._("Error in Leave Encashment Formula: {0}").format(str(e)),
			title=frappe._("Formula Error")
		)


def get_data_for_eval(employee, salary_structure, encashment_date):
	"""
	Prepare data dictionary for formula evaluation.
	Similar to salary_slip.get_data_for_eval()
	"""
	data = frappe._dict()

	# Get Salary Structure Assignment data
	assignment = frappe.db.get_value(
		"Salary Structure Assignment",
		filters={
			"employee": employee,
			"salary_structure": salary_structure,
			"docstatus": 1,
			"from_date": ["<=", encashment_date],
		},
		fieldname=["base", "variable", "leave_encashment_amount_per_day"],
		order_by="from_date desc",
		as_dict=True,
	)

	if assignment:
		data.update(assignment)

	# Get Employee data
	employee_doc = frappe.get_cached_doc("Employee", employee)
	data.update(employee_doc.as_dict())

	# Get Salary Component abbreviations with their amounts from Salary Structure
	component_amounts = get_salary_component_amounts(salary_structure, data)
	data.update(component_amounts)

	return data


def get_salary_component_amounts(salary_structure, data):
	"""
	Get salary component amounts from the salary structure.
	Returns a dict mapping abbreviation to amount.
	"""
	component_map = {}

	# Initialize all component abbreviations to 0
	all_components = frappe.get_all(
		"Salary Component",
		fields=["salary_component_abbr", "name"]
	)
	for comp in all_components:
		if comp.salary_component_abbr:
			component_map[comp.salary_component_abbr] = 0

	# Get amounts from salary structure
	structure_doc = frappe.get_cached_doc("Salary Structure", salary_structure)

	for row in structure_doc.get("earnings", []):
		abbr = frappe.get_cached_value("Salary Component", row.salary_component, "salary_component_abbr")
		if abbr:
			if row.amount_based_on_formula and row.formula:
				# Evaluate the formula
				try:
					amount = flt(frappe.safe_eval(row.formula, {"flt": flt, "int": int, "float": float, "round": round}, data))
				except Exception:
					amount = flt(row.amount)
			else:
				amount = flt(row.amount)
			component_map[abbr] = amount
			# Also update data dict so dependent formulas can use it
			data[abbr] = amount

	return component_map
