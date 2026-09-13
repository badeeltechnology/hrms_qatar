# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

"""
Vacation Salary Utility Functions

Shared functions for vacation salary calculations used by:
- Vacation Salary doctype
- Employee Liability Report
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, date_diff


def get_vacation_salary_settings():
	"""Get vacation salary settings from HRMS Qatar Settings."""
	return frappe.get_single("HRMS Qatar Settings")


def get_days_in_year():
	"""Get days in year setting (365, 360, or 335)."""
	settings = get_vacation_salary_settings()
	return cint(settings.days_in_year) or 365


def get_calculation_start_date(employee):
	"""
	Get vacation salary calculation start date for employee.
	Priority: last rejoining date > opening_last_rejoining_date > date_of_joining
	"""
	from hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining import (
		get_last_rejoining_date,
	)

	start_date = get_last_rejoining_date(employee)
	if not start_date:
		start_date = frappe.db.get_value("Employee", employee, "date_of_joining")

	return start_date


def get_total_service_years(employee, calculation_date=None):
	"""
	Calculate total service years from date of joining.
	Used for rule matching.
	"""
	date_of_joining = frappe.db.get_value("Employee", employee, "date_of_joining")
	if not date_of_joining:
		return 0

	calculation_date = calculation_date or getdate()
	doj = getdate(date_of_joining)
	end = getdate(calculation_date)

	if doj >= end:
		return 0

	total_days = date_diff(end, doj)
	days_in_year = get_days_in_year()

	return flt(total_days / days_in_year, 2)


def get_service_period_details(employee, calculation_date=None):
	"""
	Get service period details for vacation salary calculation.

	Returns dict with:
	- calculation_start_date: start of current service period (rejoining or DOJ)
	- calculation_date: end date for calculation
	- days_worked: days in current period
	- years_of_service: years in current period
	- total_service_years: total years from DOJ (for rule matching)
	- days_in_year: days in year setting used
	"""
	calculation_date = calculation_date or getdate()
	calculation_start_date = get_calculation_start_date(employee)

	if not calculation_start_date:
		return None

	start = getdate(calculation_start_date)
	end = getdate(calculation_date)

	if start >= end:
		return None

	days_worked = date_diff(end, start)
	days_in_year = get_days_in_year()
	years_of_service = flt(days_worked / days_in_year, 2)
	total_service_years = get_total_service_years(employee, calculation_date)

	return {
		"calculation_start_date": calculation_start_date,
		"calculation_date": calculation_date,
		"days_worked": days_worked,
		"years_of_service": years_of_service,
		"total_service_years": total_service_years,
		"days_in_year": days_in_year,
	}


def get_vacation_salary_rule(employee, total_service_years=None):
	"""
	Get matching vacation salary rule based on service years and department.

	Priority:
	1. Rules with matching department (more specific)
	2. Rules without department (generic)
	3. Within same specificity, use priority field

	Args:
		employee: Employee ID
		total_service_years: Total years from DOJ (if not provided, will be calculated)

	Returns:
		Matching rule row or None
	"""
	if total_service_years is None:
		total_service_years = get_total_service_years(employee)

	department = frappe.db.get_value("Employee", employee, "department")
	settings = get_vacation_salary_settings()

	if not settings.vacation_salary_rules:
		return None

	matching_rules = []
	for rule in settings.vacation_salary_rules:
		# Check minimum service years
		if total_service_years < flt(rule.min_service_years):
			continue

		# Check maximum service years (0 means no limit)
		if rule.max_service_years and total_service_years >= flt(rule.max_service_years):
			continue

		# Check department match
		if rule.department and rule.department != department:
			continue

		# Calculate specificity score
		# Department match gets higher priority (1000 bonus)
		# Lower priority number = higher priority
		specificity = (1000 if rule.department else 0) - (rule.priority or 0)
		matching_rules.append((specificity, rule))

	if matching_rules:
		# Sort by specificity (descending) to get most specific rule first
		matching_rules.sort(key=lambda x: x[0], reverse=True)
		return matching_rules[0][1]

	return None


def get_vacation_days_entitled(employee, calculation_date=None):
	"""
	Calculate vacation days entitled based on service period and rules.

	Returns dict with:
	- vacation_days_entitled: pro-rated vacation days
	- annual_entitlement: days per year from matched rule
	- matched_rule: name of matched rule
	- calculation_formula: formula string for display
	- service_details: full service period details
	"""
	service_details = get_service_period_details(employee, calculation_date)
	if not service_details:
		return None

	rule = get_vacation_salary_rule(employee, service_details["total_service_years"])
	if not rule:
		return {
			"vacation_days_entitled": 0,
			"annual_entitlement": 0,
			"matched_rule": None,
			"calculation_formula": None,
			"service_details": service_details,
		}

	days_worked = service_details["days_worked"]
	days_in_year = service_details["days_in_year"]
	annual_vacation_days = rule.annual_vacation_days

	vacation_days_entitled = flt((days_worked / days_in_year) * annual_vacation_days, 1)

	calculation_formula = (
		f"({days_worked} / {days_in_year}) × {annual_vacation_days} = {vacation_days_entitled}"
	)

	return {
		"vacation_days_entitled": vacation_days_entitled,
		"annual_entitlement": annual_vacation_days,
		"matched_rule": rule.rule_name,
		"calculation_formula": calculation_formula,
		"service_details": service_details,
	}


def get_per_day_rate(employee, calculation_date=None):
	"""
	Get per-day rate for vacation salary calculation.

	Returns per-day rate amount.
	"""
	from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import (
		get_assigned_salary_structure,
	)

	calculation_date = calculation_date or getdate()
	salary_structure = get_assigned_salary_structure(employee, calculation_date)

	if not salary_structure:
		return 0

	structure_doc = frappe.get_cached_doc("Salary Structure", salary_structure)

	# Check if formula-based calculation is enabled
	if (
		structure_doc.get("custom_leave_encashment_based_on_formula")
		and structure_doc.get("custom_leave_encashment_formula")
	):
		return evaluate_encashment_formula(
			employee,
			salary_structure,
			calculation_date,
			structure_doc.custom_leave_encashment_formula,
		)

	# Fallback to fixed rate from assignment or structure
	rate = frappe.db.get_value(
		"Salary Structure Assignment",
		filters={
			"employee": employee,
			"salary_structure": salary_structure,
			"docstatus": 1,
			"from_date": ["<=", calculation_date],
		},
		fieldname="leave_encashment_amount_per_day",
		order_by="from_date desc",
	)

	if not rate:
		rate = frappe.db.get_value(
			"Salary Structure", salary_structure, "leave_encashment_amount_per_day"
		)

	return flt(rate)


def get_days_already_encashed(employee, calculation_start_date, as_of_date=None):
	"""
	Get total days already encashed for an employee from submitted Vacation Salary records.

	Args:
		employee: Employee ID
		calculation_start_date: Start date of service period
		as_of_date: Optional date filter - only count encashments with calculation_date <= as_of_date

	Returns:
		Total days already encashed
	"""
	if not employee or not calculation_start_date:
		return 0

	if as_of_date:
		result = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(days_to_encash), 0) as total_encashed
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND calculation_start_date = %s
				AND calculation_date <= %s
				AND docstatus = 1
			""",
			(employee, calculation_start_date, as_of_date),
			as_dict=True
		)
	else:
		result = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(days_to_encash), 0) as total_encashed
			FROM `tabVacation Salary`
			WHERE employee = %s
				AND calculation_start_date = %s
				AND docstatus = 1
			""",
			(employee, calculation_start_date),
			as_dict=True
		)

	return flt(result[0].total_encashed if result else 0, 1)


def calculate_vacation_salary(employee, calculation_date=None, precision=2):
	"""
	Calculate complete vacation salary for an employee.

	Returns dict with all calculation details:
	- vacation_days_entitled: Total entitled days
	- days_already_encashed: Days already claimed in submitted records
	- remaining_days: Days available for encashment
	- annual_entitlement
	- matched_rule
	- per_day_rate
	- vacation_salary_amount: Full entitlement amount
	- remaining_vacation_salary: Amount for remaining days (liability)
	- service_details (calculation_start_date, days_worked, years_of_service, total_service_years)
	- calculation_formula
	"""
	entitlement = get_vacation_days_entitled(employee, calculation_date)
	if not entitlement:
		return None

	per_day_rate = get_per_day_rate(employee, calculation_date)
	vacation_days_entitled = flt(entitlement["vacation_days_entitled"], 1)
	vacation_salary_amount = flt(
		flt(vacation_days_entitled) * flt(per_day_rate), precision
	)

	# Get days already encashed from submitted Vacation Salary records
	# Only count encashments with calculation_date <= the report's calculation_date
	service_details = entitlement["service_details"]
	calculation_start_date = service_details.get("calculation_start_date") if service_details else None
	days_already_encashed = get_days_already_encashed(employee, calculation_start_date, calculation_date)

	remaining_days = flt(vacation_days_entitled - days_already_encashed, 1)
	remaining_vacation_salary = flt(flt(remaining_days) * flt(per_day_rate), precision)

	return {
		"vacation_days_entitled": vacation_days_entitled,
		"days_already_encashed": days_already_encashed,
		"remaining_days": remaining_days,
		"annual_entitlement": entitlement["annual_entitlement"],
		"matched_rule": entitlement["matched_rule"],
		"calculation_formula": entitlement["calculation_formula"],
		"per_day_rate": per_day_rate,
		"vacation_salary_amount": vacation_salary_amount,
		"remaining_vacation_salary": remaining_vacation_salary,
		"service_details": service_details,
	}


def evaluate_encashment_formula(employee, salary_structure, encashment_date, formula):
	"""
	Evaluate the encashment formula with available variables.

	Available variables:
	- base: Base salary from Salary Structure Assignment
	- variable: Variable salary from Salary Structure Assignment
	- Employee fields: All employee document fields
	- Salary Component abbreviations: e.g., BS for Basic Salary
	"""
	data = _get_data_for_eval(employee, salary_structure, encashment_date)

	whitelisted_globals = {
		"int": int,
		"float": float,
		"round": round,
		"flt": flt,
	}

	# Use a defaultdict-like wrapper so missing variables evaluate to 0
	# instead of raising NameError (handles different salary structures per company)
	class DefaultDict(dict):
		def __missing__(self, key):
			return 0

	data = DefaultDict(data)

	try:
		result = frappe.safe_eval(formula, whitelisted_globals, data)
		return flt(result)
	except Exception as e:
		frappe.log_error(
			f"Error evaluating encashment formula: {formula}\nError: {str(e)}",
			"Encashment Formula Error"
		)
		frappe.throw(
			_("Error in Encashment Formula: {0}").format(str(e)),
			title=_("Formula Error")
		)


def _get_data_for_eval(employee, salary_structure, encashment_date):
	"""
	Prepare data dictionary for formula evaluation.
	Similar to salary_slip.get_data_for_eval()
	"""
	data = frappe._dict()

	# Get Salary Structure Assignment data (all fields including custom ones)
	assignment_name = frappe.db.get_value(
		"Salary Structure Assignment",
		filters={
			"employee": employee,
			"salary_structure": salary_structure,
			"docstatus": 1,
			"from_date": ["<=", encashment_date],
		},
		order_by="from_date desc",
	)

	if assignment_name:
		assignment_doc = frappe.get_cached_doc("Salary Structure Assignment", assignment_name)
		data.update(assignment_doc.as_dict())

	# Get Employee data
	employee_doc = frappe.get_cached_doc("Employee", employee)
	data.update(employee_doc.as_dict())

	# Get Salary Component abbreviations with their amounts from Salary Structure
	component_amounts = _get_salary_component_amounts(salary_structure, data)
	data.update(component_amounts)

	return data


def _get_salary_component_amounts(salary_structure, data):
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
