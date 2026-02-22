# Copyright (c) 2024, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe.utils import flt

from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import (
	get_assigned_salary_structure,
)


def set_encashment_amount(doc, method=None):
	"""
	Override set_encashment_amount to support formula-based calculation.

	This hook is called during validate to calculate encashment amount
	using either a fixed rate or a formula (e.g., base / 30).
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
