# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class HRMSQatarSettings(Document):
	pass


@frappe.whitelist()
def get_employee_date_fields():
	meta = frappe.get_meta("Employee")
	return [
		{"fieldname": f.fieldname, "label": f.label or f.fieldname}
		for f in meta.fields
		if f.fieldtype == "Date" and not f.hidden
	]


@frappe.whitelist()
def get_employee_text_fields():
	"""Get all text-type fields from Employee doctype for document numbers."""
	meta = frappe.get_meta("Employee")
	return [
		{"fieldname": f.fieldname, "label": f.label or f.fieldname}
		for f in meta.fields
		if f.fieldtype in ("Data", "Small Text", "Int", "Long Int") and not f.hidden
	]
