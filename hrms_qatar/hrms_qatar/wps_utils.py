# Copyright (c) 2024, Badeel Technology and contributors
# For license information, please see license.txt

import re
import frappe
from frappe.utils import flt


def get_wps_component_mappings():
	"""Fetch all WPS component mappings from settings."""
	try:
		mappings = frappe.db.sql("""
			SELECT
				field_name,
				mapping_type,
				salary_component,
				formula,
				description
			FROM `tabWPS Salary Component Mapping`
			WHERE parent = 'WPS Settings'
			AND parenttype = 'WPS Settings'
			ORDER BY idx
		""", as_dict=True)
		return mappings
	except Exception:
		return []


def safe_eval_expr(expr):
	"""Safely evaluate mathematical expressions."""
	allowed_chars = "0123456789+-*/()."
	expr_clean = "".join(c for c in str(expr) if c in allowed_chars or c.isspace())

	if not expr_clean or expr_clean.isspace():
		return 0

	try:
		return eval(expr_clean, {"__builtins__": {}}, {})
	except Exception:
		return 0


def evaluate_formula(formula, salary_slip_name, calculated_values=None):
	"""
	Evaluate formula with support for:
	- [Component Name] - fetch from salary details
	- Field references - use already calculated values
	- Basic math operations (+, -, *, /)
	- Special variables: NET_SALARY, TOTAL_DEDUCTION, GROSS_PAY, BASIC
	"""
	if not formula:
		return 0

	calculated_values = calculated_values or {}
	formula_work = str(formula)

	# Replace [Component Names] with actual values
	component_pattern = r"\[([^\]]+)\]"
	components = re.findall(component_pattern, formula_work)

	for component in components:
		value = frappe.db.sql("""
			SELECT COALESCE(SUM(amount), 0) as total
			FROM `tabSalary Detail`
			WHERE parent = %s
			AND salary_component = %s
		""", (salary_slip_name, component), as_dict=True)

		amount = value[0].total if value else 0
		formula_work = formula_work.replace(f"[{component}]", str(amount))

	# Replace field references
	for field_name in ["basic_salary", "housing_allowance", "food_allowance",
					   "transportation_allowance", "ot_allowance", "extra_income"]:
		if field_name in calculated_values:
			formula_work = re.sub(
				r"\b" + field_name + r"\b",
				str(calculated_values[field_name]),
				formula_work
			)

	# Replace special variables
	special_vars = {
		"NET_SALARY": calculated_values.get("net_salary", 0),
		"TOTAL_DEDUCTION": calculated_values.get("total_deduction", 0),
		"BASIC": calculated_values.get("basic_salary", 0),
		"GROSS_PAY": calculated_values.get("gross_pay", 0),
	}

	for var_name, var_value in special_vars.items():
		formula_work = formula_work.replace(var_name, str(var_value))

	try:
		result = safe_eval_expr(formula_work)
		return flt(result, 2)
	except Exception as e:
		frappe.log_error(
			f"Error evaluating WPS formula: {formula} -> {formula_work}",
			f"WPS Formula Error: {str(e)}"
		)
		return 0


def calculate_salary_breakdowns(row, wps_format="V1 - Simple"):
	"""Calculate all salary components based on WPS mappings or fallback."""
	mappings = get_wps_component_mappings()

	# Initialize result
	result = {
		"basic_salary": 0,
		"housing_allowance": 0,
		"food_allowance": 0,
		"transportation_allowance": 0,
		"ot_allowance": 0,
		"extra_income": 0,
		"net_salary": flt(row.get("net_salary", 0)),
		"total_deduction": flt(row.get("total_deduction", 0)),
		"gross_pay": flt(row.get("gross_pay", 0)) or (
			flt(row.get("net_salary", 0)) + flt(row.get("total_deduction", 0))
		),
	}

	if not mappings:
		# Fallback to default logic
		return calculate_salary_breakdowns_fallback(row, wps_format)

	# Process mappings
	for mapping in mappings:
		field_name = mapping.get("field_name")
		if not field_name or field_name not in result:
			continue

		if mapping.get("mapping_type") == "Single Component" and mapping.get("salary_component"):
			value = frappe.db.sql("""
				SELECT COALESCE(SUM(amount), 0) as total
				FROM `tabSalary Detail`
				WHERE parent = %s
				AND salary_component = %s
			""", (row.get("name"), mapping.get("salary_component")), as_dict=True)

			result[field_name] = flt(value[0].total if value else 0, 2)

		elif mapping.get("mapping_type") == "Formula" and mapping.get("formula"):
			result[field_name] = evaluate_formula(
				mapping.get("formula"),
				row.get("name"),
				result
			)

		elif mapping.get("mapping_type") == "Remaining Balance":
			if mapping.get("formula"):
				calculated_value = evaluate_formula(
					mapping.get("formula"),
					row.get("name"),
					result
				)
			else:
				# Default: gross_pay minus all mapped amounts
				mapped_total = sum([
					result.get("basic_salary", 0),
					result.get("housing_allowance", 0),
					result.get("food_allowance", 0),
					result.get("transportation_allowance", 0),
					result.get("ot_allowance", 0),
				])
				calculated_value = flt(result.get("gross_pay", 0) - mapped_total, 2)

			result[field_name] = max(0, calculated_value)

	# Clean up internal fields
	for key in ["net_salary", "total_deduction", "gross_pay"]:
		if key in result:
			del result[key]

	return result


def calculate_salary_breakdowns_fallback(row, wps_format="V1 - Simple"):
	"""Fallback function using default component names."""
	salary_slip_name = row.get("name")

	# Get Basic Salary
	basic = frappe.db.sql("""
		SELECT COALESCE(SUM(default_amount), SUM(amount), 0) as total
		FROM `tabSalary Detail`
		WHERE parent = %s
		AND (abbr = 'B' OR salary_component LIKE '%%Basic%%')
		AND parenttype = 'Salary Slip'
	""", (salary_slip_name,), as_dict=True)
	basic_salary = flt(basic[0].total if basic else 0, 2)

	if wps_format == "V2 - Detailed":
		# Get Housing Allowance
		housing = frappe.db.sql("""
			SELECT COALESCE(SUM(amount), 0) as total
			FROM `tabSalary Detail`
			WHERE parent = %s
			AND (salary_component LIKE '%%Housing%%' OR salary_component LIKE '%%HRA%%')
		""", (salary_slip_name,), as_dict=True)
		housing_allowance = flt(housing[0].total if housing else 0, 2)

		# Get Food Allowance
		food = frappe.db.sql("""
			SELECT COALESCE(SUM(amount), 0) as total
			FROM `tabSalary Detail`
			WHERE parent = %s
			AND salary_component LIKE '%%Food%%'
		""", (salary_slip_name,), as_dict=True)
		food_allowance = flt(food[0].total if food else 0, 2)

		# Get Transportation Allowance
		transport = frappe.db.sql("""
			SELECT COALESCE(SUM(amount), 0) as total
			FROM `tabSalary Detail`
			WHERE parent = %s
			AND (salary_component LIKE '%%Transport%%' OR salary_component LIKE '%%Travel%%')
		""", (salary_slip_name,), as_dict=True)
		transportation_allowance = flt(transport[0].total if transport else 0, 2)

		# Get OT Allowance
		ot = frappe.db.sql("""
			SELECT COALESCE(SUM(amount), 0) as total
			FROM `tabSalary Detail`
			WHERE parent = %s
			AND (salary_component LIKE '%%Overtime%%' OR salary_component LIKE '%%OT%%')
		""", (salary_slip_name,), as_dict=True)
		ot_allowance = flt(ot[0].total if ot else 0, 2)

		# Calculate extra income (remaining)
		gross_pay = flt(row.get("gross_pay", 0)) or (flt(row.get("net_salary", 0)) + flt(row.get("total_deduction", 0)))
		mapped_total = basic_salary + housing_allowance + food_allowance + transportation_allowance + ot_allowance
		extra_income = max(0, gross_pay - mapped_total)

		return {
			"basic_salary": basic_salary,
			"housing_allowance": housing_allowance,
			"food_allowance": food_allowance,
			"transportation_allowance": transportation_allowance,
			"ot_allowance": ot_allowance,
			"extra_income": flt(extra_income, 2),
		}
	else:
		# V1 Format - Simple (Basic + Extra Income)
		gross_pay = flt(row.get("gross_pay", 0)) or (flt(row.get("net_salary", 0)) + flt(row.get("total_deduction", 0)))
		extra_income = max(0, gross_pay - basic_salary)

		return {
			"basic_salary": basic_salary,
			"housing_allowance": 0,
			"food_allowance": 0,
			"transportation_allowance": 0,
			"ot_allowance": 0,
			"extra_income": flt(extra_income, 2),
		}
