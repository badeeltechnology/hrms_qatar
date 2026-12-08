# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

"""Air ticket entitlement.

An employee earns one ticket every N months. N comes from the Air Ticket Rules in HRMS Qatar
Settings (matched by department and service years, like the vacation rules) unless the employee
has an override. The cycle starts from the employee's last counted ticket, then the opening last
ticket date on the Employee, then the date of joining.

Used by the Air Ticket form, the Vacation Request dashboard and the Air Ticket Entitlement report.
"""

import frappe
from frappe.utils import add_months, cint, date_diff, flt, getdate

from hrms_qatar.hrms_qatar.utils.vacation_salary import get_total_service_years


def get_air_ticket_rule(employee, total_service_years=None, department=None):
	"""Most specific matching Air Ticket Rule: department rules first, then lower priority."""
	settings = frappe.get_cached_doc("HRMS Qatar Settings")
	rules = settings.get("air_ticket_rules") or []
	if not rules:
		return None

	if total_service_years is None:
		total_service_years = get_total_service_years(employee)
	if department is None:
		department = frappe.db.get_value("Employee", employee, "department")

	matches = []
	for rule in rules:
		if total_service_years < flt(rule.min_service_years):
			continue
		if rule.max_service_years and total_service_years >= flt(rule.max_service_years):
			continue
		if rule.department and rule.department != department:
			continue
		matches.append(((1000 if rule.department else 0) - cint(rule.priority), rule))

	if not matches:
		return None
	matches.sort(key=lambda x: x[0], reverse=True)
	return matches[0][1]


def get_last_ticket_date(employee, before=None, exclude=None):
	"""Departure date of the latest submitted ticket that counts against the entitlement."""
	filters = {"employee": employee, "docstatus": 1, "counts_against_entitlement": 1}
	if before:
		filters["departure_date"] = ["<", before]
	if exclude:
		filters["name"] = ["!=", exclude]
	last = frappe.get_all(
		"Air Ticket", filters=filters, fields=["departure_date"], order_by="departure_date desc", limit=1
	)
	return getdate(last[0].departure_date) if last else None


def get_ticket_entitlement(employee, on_date=None, exclude=None, employee_doc=None):
	"""Where the employee stands on `on_date`.

	Returns a dict: eligible, rule, months, ticket_type, travel_class, max_ticket_cost,
	cycle_start, cycle_start_source, entitled_from, status ("Due" / "Not Due" / "Not Eligible" /
	"No Rule") and days_to_due (negative when overdue).
	"""
	on_date = getdate(on_date)
	emp = employee_doc or frappe.db.get_value(
		"Employee",
		employee,
		[
			"department",
			"date_of_joining",
			"air_ticket_eligible",
			"opening_last_ticket_date",
			"air_ticket_months_override",
		],
		as_dict=True,
	)
	result = frappe._dict(
		eligible=bool(cint(emp.air_ticket_eligible)) if emp.get("air_ticket_eligible") is not None else True,
		rule=None,
		months=0,
		ticket_type=None,
		travel_class=None,
		max_ticket_cost=0,
		cycle_start=None,
		cycle_start_source=None,
		entitled_from=None,
		status=None,
		days_to_due=None,
	)

	last = get_last_ticket_date(employee, before=on_date, exclude=exclude)
	if last:
		result.cycle_start, result.cycle_start_source = last, "Last Ticket"
	elif emp.opening_last_ticket_date:
		result.cycle_start, result.cycle_start_source = getdate(emp.opening_last_ticket_date), "Opening Last Ticket"
	elif emp.date_of_joining:
		result.cycle_start, result.cycle_start_source = getdate(emp.date_of_joining), "Date of Joining"

	if not result.eligible:
		result.status = "Not Eligible"
		return result

	service_years = get_total_service_years(employee, on_date)
	rule = get_air_ticket_rule(employee, service_years, emp.department)
	if rule:
		result.rule = rule.rule_name
		result.months = cint(rule.entitlement_months)
		result.ticket_type = rule.ticket_type
		result.travel_class = rule.travel_class
		result.max_ticket_cost = flt(rule.max_ticket_cost)
	if cint(emp.air_ticket_months_override):
		result.months = cint(emp.air_ticket_months_override)
		result.rule = (result.rule + " (employee override)") if result.rule else "Employee Override"

	if not result.months or not result.cycle_start:
		result.status = "No Rule"
		return result

	result.entitled_from = getdate(add_months(result.cycle_start, result.months))
	result.days_to_due = date_diff(result.entitled_from, on_date)
	result.status = "Due" if on_date >= result.entitled_from else "Not Due"
	return result


@frappe.whitelist()
def get_entitlement_for_form(employee, on_date=None, exclude=None):
	"""Entitlement summary for the Vacation Request and Air Ticket forms."""
	frappe.has_permission("Employee", "read", employee, throw=True)
	return get_ticket_entitlement(employee, on_date, exclude)
