# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, fmt_money


class Letter(Document):
	def validate(self):
		self.set_employee_details()

	def set_employee_details(self):
		if self.employee:
			emp = frappe.db.get_value(
				"Employee", self.employee,
				["employee_name", "designation", "department", "company"],
				as_dict=True,
			)
			if emp:
				self.employee_name = emp.employee_name
				self.designation = emp.designation
				self.department = emp.department
				if not self.company:
					self.company = emp.company

	def get_template_context(self):
		"""Build full Jinja context with all employee + salary data.
		Any field on Employee or Salary Structure Assignment is automatically available.
		"""
		context = self.as_dict()
		currency = frappe.db.get_value("Company", self.company, "default_currency") or "QAR"
		context["currency"] = currency
		context["formatted_date"] = formatdate(self.date)

		if not self.employee:
			return context

		# Load FULL employee doc — every field accessible via {{ employee.fieldname }}
		# AND flattened for direct access: {{ employee_name }}, {{ designation }}, etc.
		emp = frappe.get_doc("Employee", self.employee)
		context["employee_doc"] = emp
		for field in emp.meta.fields:
			if field.fieldtype not in ("Section Break", "Column Break", "Tab Break", "HTML", "Table"):
				val = emp.get(field.fieldname)
				if val is not None:
					context[field.fieldname] = val

		context["formatted_joining_date"] = formatdate(emp.date_of_joining) if emp.date_of_joining else ""

		# Salary from latest Salary Structure Assignment
		ssa = _get_latest_ssa(self.employee)
		if ssa:
			context["salary_doc"] = ssa
			housing = flt(ssa.custom_hra) or flt(ssa.get("custom_housing_allowance"))
			context["basic_salary"] = flt(ssa.base)
			context["housing_allowance"] = housing
			context["food_allowance"] = flt(ssa.custom_food_allowance)
			context["transportation"] = flt(ssa.custom_transportation)
			context["other_allowance"] = flt(ssa.custom_other_allowance)
			context["mobile_allowance"] = flt(ssa.custom_mobile_allowance)
			context["total_salary"] = (
				context["basic_salary"] + housing + context["food_allowance"]
				+ context["transportation"] + context["other_allowance"]
				+ context["mobile_allowance"]
			)

			# Formatted currency values
			for key in ["basic_salary", "housing_allowance", "food_allowance",
						"transportation", "other_allowance", "mobile_allowance", "total_salary"]:
				context["formatted_" + key] = fmt_money(context[key], currency=currency)

			# Expose all SSA fields with ssa_ prefix
			for field in frappe.get_meta("Salary Structure Assignment").fields:
				if field.fieldtype not in ("Section Break", "Column Break", "Tab Break", "HTML"):
					context["ssa_" + field.fieldname] = ssa.get(field.fieldname)

		return context


def _get_latest_ssa(employee):
	name = frappe.db.get_value(
		"Salary Structure Assignment",
		{"employee": employee, "docstatus": 1},
		"name",
		order_by="from_date desc",
	)
	return frappe.get_doc("Salary Structure Assignment", name) if name else None


@frappe.whitelist()
def get_employee_letter_data(employee):
	"""Fetch employee + salary data for form preview."""
	if not employee or not frappe.db.exists("Employee", employee):
		return {}

	emp = frappe.db.get_value(
		"Employee", employee,
		["employee_name", "designation", "department", "company", "date_of_joining"],
		as_dict=True,
	)
	result = dict(emp) if emp else {}

	ssa = _get_latest_ssa(employee)
	if ssa:
		housing = flt(ssa.custom_hra) or flt(ssa.get("custom_housing_allowance"))
		result["basic_salary"] = flt(ssa.base)
		result["housing_allowance"] = housing
		result["food_allowance"] = flt(ssa.custom_food_allowance)
		result["transportation"] = flt(ssa.custom_transportation)
		result["other_allowance"] = flt(ssa.custom_other_allowance)
		result["mobile_allowance"] = flt(ssa.custom_mobile_allowance)
		result["total_salary"] = (
			result["basic_salary"] + housing + result["food_allowance"]
			+ result["transportation"] + result["other_allowance"]
			+ result["mobile_allowance"]
		)

	return result


@frappe.whitelist()
def render_letter_template(template_name, doc_name):
	"""Render a letter template with the document's full context."""
	template = frappe.get_doc("Letter Template", template_name)
	doc = frappe.get_doc("Letter", doc_name)
	context = doc.get_template_context()

	return {
		"subject": frappe.render_template(template.subject, context),
		"content": frappe.render_template(template.content, context),
	}


@frappe.whitelist()
def get_available_variables(employee):
	"""Return all available template variables for an employee — for the preview table."""
	if not employee:
		return {}

	emp = frappe.get_doc("Employee", employee)
	variables = {}

	for field in emp.meta.fields:
		if field.fieldtype not in ("Section Break", "Column Break", "Tab Break", "HTML", "Table"):
			val = emp.get(field.fieldname)
			if val is not None and val != "" and val != 0:
				variables[field.fieldname] = {
					"label": field.label or field.fieldname,
					"value": str(val),
					"source": "Employee",
				}

	ssa = _get_latest_ssa(employee)
	if ssa:
		housing = flt(ssa.custom_hra) or flt(ssa.get("custom_housing_allowance"))
		for key, label, val in [
			("basic_salary", "Basic Salary", flt(ssa.base)),
			("housing_allowance", "Housing Allowance", housing),
			("food_allowance", "Food Allowance", flt(ssa.custom_food_allowance)),
			("transportation", "Transportation", flt(ssa.custom_transportation)),
			("other_allowance", "Other Allowance", flt(ssa.custom_other_allowance)),
			("mobile_allowance", "Mobile Allowance", flt(ssa.custom_mobile_allowance)),
			("total_salary", "Total Salary", flt(ssa.base) + housing + flt(ssa.custom_food_allowance)
				+ flt(ssa.custom_transportation) + flt(ssa.custom_other_allowance) + flt(ssa.custom_mobile_allowance)),
		]:
			variables[key] = {"label": label, "value": str(val), "source": "Salary"}

	return variables
