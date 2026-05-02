import frappe
from frappe.utils import flt

import hrms.overrides.employee_payment_entry as _employee_pe

# Monkey-patch the internal functions to support Vacation Salary

_original_get_party_account = _employee_pe.get_party_account
_original_get_grand_total = _employee_pe.get_grand_total_and_outstanding_amount
_original_get_total_amount = _employee_pe.get_total_amount_and_exchange_rate
_original_get_ref_details = _employee_pe.get_reference_details_for_employee


def _patched_get_party_account(doc):
	if doc.doctype == "Vacation Salary":
		return doc.payable_account
	return _original_get_party_account(doc)


def _patched_get_grand_total(doc, party_amount, party_account_currency):
	if doc.doctype == "Vacation Salary":
		grand_total = flt(doc.vacation_salary_amount, 2)
		outstanding = flt(grand_total - flt(doc.paid_amount), 2)
		if party_amount:
			outstanding = min(flt(party_amount, 2), outstanding)
		return grand_total, outstanding
	if party_amount:
		party_amount = flt(party_amount)
		return party_amount, party_amount
	return _original_get_grand_total(doc, party_amount, party_account_currency)


def _patched_get_total_amount(ref_doc, party_account_currency, company_currency):
	if ref_doc.doctype == "Vacation Salary":
		return flt(ref_doc.vacation_salary_amount), 1
	return _original_get_total_amount(ref_doc, party_account_currency, company_currency)


def _patched_get_ref_details(reference_doctype, reference_name, party_account_currency):
	if reference_doctype == "Vacation Salary":
		ref_doc = frappe.get_doc(reference_doctype, reference_name)
		outstanding = flt(flt(ref_doc.vacation_salary_amount) - flt(ref_doc.paid_amount), 2)
		return frappe._dict(
			{
				"due_date": ref_doc.get("due_date"),
				"total_amount": flt(ref_doc.vacation_salary_amount, 2),
				"outstanding_amount": outstanding,
				"exchange_rate": 1,
			}
		)
	return _original_get_ref_details(reference_doctype, reference_name, party_account_currency)


# Apply patches
_employee_pe.get_party_account = _patched_get_party_account
_employee_pe.get_grand_total_and_outstanding_amount = _patched_get_grand_total
_employee_pe.get_total_amount_and_exchange_rate = _patched_get_total_amount
_employee_pe.get_reference_details_for_employee = _patched_get_ref_details


class PaymentEntryQatarMixin:
	def get_valid_reference_doctypes(self):
		valid = super().get_valid_reference_doctypes()
		if self.party_type == "Employee" and valid:
			return (*valid, "Vacation Salary")
		return valid


@frappe.whitelist()
def get_payment_entry_for_employee(dt, dn, party_amount=None, bank_account=None, bank_amount=None):
	if party_amount:
		party_amount = flt(party_amount)
	return _employee_pe.get_payment_entry_for_employee(dt, dn, party_amount, bank_account, bank_amount)


@frappe.whitelist()
def get_payment_entry(dt, dn, party_amount=None, bank_account=None, bank_amount=None,
	party_type=None, payment_type=None, reference_date=None):
	"""Override standard ERPNext get_payment_entry to handle Vacation Salary."""
	if dt == "Vacation Salary":
		return get_payment_entry_for_employee(dt, dn, party_amount, bank_account, bank_amount)

	from erpnext.accounts.doctype.payment_entry.payment_entry import (
		get_payment_entry as _original_get_payment_entry,
	)
	return _original_get_payment_entry(
		dt, dn, party_amount=party_amount, bank_account=bank_account,
		bank_amount=bank_amount, party_type=party_type, payment_type=payment_type,
		reference_date=reference_date,
	)


@frappe.whitelist()
def get_payment_reference_details(
	reference_doctype, reference_name, party_account_currency, party_type=None, party=None
):
	if reference_doctype == "Vacation Salary":
		return _patched_get_ref_details(reference_doctype, reference_name, party_account_currency)
	return _employee_pe.get_payment_reference_details(
		reference_doctype, reference_name, party_account_currency, party_type, party
	)
