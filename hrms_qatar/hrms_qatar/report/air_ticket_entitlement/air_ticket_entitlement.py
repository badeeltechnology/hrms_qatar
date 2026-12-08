# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import getdate

from hrms_qatar.hrms_qatar.utils.air_ticket import get_ticket_entitlement


def execute(filters=None):
	filters = frappe._dict(filters or {})
	on_date = getdate(filters.as_on_date)
	return get_columns(), get_data(filters, on_date)


def get_columns():
	return [
		{"label": _("Employee"), "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 120},
		{"label": _("Employee Name"), "fieldname": "employee_name", "fieldtype": "Data", "width": 190},
		{"label": _("Department"), "fieldname": "department", "fieldtype": "Link", "options": "Department", "width": 150},
		{"label": _("Home Airport"), "fieldname": "home_airport", "fieldtype": "Data", "width": 100},
		{"label": _("Rule"), "fieldname": "rule", "fieldtype": "Data", "width": 150},
		{"label": _("Every (Months)"), "fieldname": "months", "fieldtype": "Int", "width": 110},
		{"label": _("Counted From"), "fieldname": "cycle_start_source", "fieldtype": "Data", "width": 140},
		{"label": _("Last Ticket / Start"), "fieldname": "cycle_start", "fieldtype": "Date", "width": 130},
		{"label": _("Entitled From"), "fieldname": "entitled_from", "fieldtype": "Date", "width": 120},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 110},
		{"label": _("Days to Due"), "fieldname": "days_to_due", "fieldtype": "Int", "width": 100},
		{"label": _("Tickets Taken"), "fieldname": "tickets_taken", "fieldtype": "Int", "width": 110},
	]


def get_data(filters, on_date):
	emp_filters = {"status": "Active"}
	for key in ("company", "department", "employee"):
		if filters.get(key):
			emp_filters[key] = filters.get(key)

	employees = frappe.get_all(
		"Employee",
		filters=emp_filters,
		fields=[
			"name",
			"employee_name",
			"department",
			"date_of_joining",
			"home_airport",
			"air_ticket_eligible",
			"opening_last_ticket_date",
			"air_ticket_months_override",
		],
		order_by="employee_name asc",
	)

	counts = {
		r.employee: r.n
		for r in frappe.get_all(
			"Air Ticket",
			filters={"docstatus": 1, "counts_against_entitlement": 1},
			fields=["employee", {"COUNT": "name", "as": "n"}],
			group_by="employee",
		)
	}

	data = []
	for emp in employees:
		ent = get_ticket_entitlement(emp.name, on_date, employee_doc=emp)
		if filters.status and ent.status != filters.status:
			continue
		data.append(
			{
				"employee": emp.name,
				"employee_name": emp.employee_name,
				"department": emp.department,
				"home_airport": emp.home_airport,
				"rule": ent.rule,
				"months": ent.months,
				"cycle_start_source": ent.cycle_start_source,
				"cycle_start": ent.cycle_start,
				"entitled_from": ent.entitled_from,
				"status": ent.status,
				"days_to_due": ent.days_to_due,
				"tickets_taken": counts.get(emp.name, 0),
			}
		)
	return data
