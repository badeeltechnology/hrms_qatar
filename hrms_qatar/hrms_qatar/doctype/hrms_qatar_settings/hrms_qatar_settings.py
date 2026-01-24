# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class HRMSQatarSettings(Document):
	pass


@frappe.whitelist()
def get_employee_date_fields():
	"""Get all Date fields from Employee doctype for selection"""
	meta = frappe.get_meta("Employee")
	date_fields = []

	for field in meta.fields:
		if field.fieldtype == "Date" and not field.hidden:
			date_fields.append({
				"fieldname": field.fieldname,
				"label": field.label or field.fieldname
			})

	return date_fields
