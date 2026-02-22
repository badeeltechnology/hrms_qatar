# Copyright (c) 2025, Badeel Technology and contributors
# For license information, please see license.txt

"""
Opening Employee Advance Import Script

This script creates Employee Advance documents from existing opening Journal Entries
and links them back to the JE rows.

USAGE (Frappe Cloud System Console):
=====================================

Preview (check data before running):
    result = frappe.call("hrms_qatar.hrms_qatar.utils.opening_employee_advance.preview_opening_je", journal_entry_name="JV-2026-00110")
    print(result)

Run Import:
    result = frappe.call("hrms_qatar.hrms_qatar.utils.opening_employee_advance.create_advances_from_opening_je", journal_entry_name="JV-2026-00110")
    print(result)

USAGE (Bench Console):
======================

    from hrms_qatar.hrms_qatar.utils.opening_employee_advance import preview_opening_je, create_advances_from_opening_je

    # Preview
    result = preview_opening_je("JV-2026-00110")
    print(result)

    # Run Import
    result = create_advances_from_opening_je("JV-2026-00110")
    print(result)

USAGE (Browser Console - F12):
==============================

    frappe.call({
        method: "hrms_qatar.hrms_qatar.utils.opening_employee_advance.preview_opening_je",
        args: { journal_entry_name: "JV-2026-00110" },
        callback: (r) => console.log(r.message)
    });

    frappe.call({
        method: "hrms_qatar.hrms_qatar.utils.opening_employee_advance.create_advances_from_opening_je",
        args: { journal_entry_name: "JV-2026-00110" },
        callback: (r) => console.log(r.message)
    });

"""

import frappe
from frappe import _
from frappe.utils import flt


@frappe.whitelist()
def create_advances_from_opening_je(journal_entry_name):
	"""
	Create Employee Advances from existing opening Journal Entry
	and link them back to the JE rows.

	This script is used to create Employee Advance documents from
	an existing opening Journal Entry that has employee debit entries
	but no reference to Employee Advance documents.

	Args:
		journal_entry_name: e.g., "JV-2026-00110"

	Returns:
		dict: Summary of created advances and any errors
	"""
	if not journal_entry_name:
		frappe.throw(_("Please provide a Journal Entry name"))

	je = frappe.get_doc("Journal Entry", journal_entry_name)

	if je.docstatus != 1:
		frappe.throw(_("Journal Entry must be submitted"))

	company = je.company
	posting_date = je.posting_date

	created_advances = []
	skipped = []
	errors = []

	for row in je.accounts:
		# Only process employee debit entries
		if row.party_type != "Employee" or flt(row.debit) <= 0:
			continue

		employee = row.party
		amount = flt(row.debit)

		# Skip if already has reference
		if row.reference_type and row.reference_name:
			skipped.append({
				"employee": employee,
				"amount": amount,
				"reason": f"Already linked to {row.reference_name}"
			})
			continue

		try:
			# Create Employee Advance
			advance = frappe.get_doc({
				"doctype": "Employee Advance",
				"employee": employee,
				"posting_date": posting_date,
				"purpose": "Opening Balance",
				"advance_amount": amount,
				"advance_account": row.account,
				"company": company,
				"repay_unclaimed_amount_from_salary": 1
			})
			advance.insert()
			advance.submit()

			# Update JE Account row with reference
			frappe.db.set_value(
				"Journal Entry Account",
				row.name,
				{
					"reference_type": "Employee Advance",
					"reference_name": advance.name
				},
				update_modified=False
			)

			# Create Advance Payment Ledger Entry
			create_advance_payment_ledger_entry(
				journal_entry_name=journal_entry_name,
				advance_name=advance.name,
				amount=amount,
				company=company
			)

			# Update Employee Advance paid_amount
			advance.reload()
			advance.set_total_advance_paid()
			advance.set_status()
			advance.db_update()

			created_advances.append({
				"employee": employee,
				"employee_name": advance.employee_name,
				"advance_name": advance.name,
				"amount": amount,
				"status": advance.status
			})

			print(f"Created: {advance.name} for {employee} - {advance.employee_name} - QAR {amount}")

		except Exception as e:
			errors.append({
				"employee": employee,
				"amount": amount,
				"error": str(e)
			})
			print(f"Error for {employee}: {str(e)}")
			frappe.db.rollback()
			continue

	frappe.db.commit()

	summary = {
		"success": True,
		"journal_entry": journal_entry_name,
		"total_processed": len(created_advances) + len(skipped) + len(errors),
		"advances_created": len(created_advances),
		"skipped": len(skipped),
		"errors": len(errors),
		"created": created_advances,
		"skipped_details": skipped,
		"error_details": errors
	}

	print("\n" + "=" * 50)
	print(f"Summary for {journal_entry_name}")
	print("=" * 50)
	print(f"Advances Created: {len(created_advances)}")
	print(f"Skipped (already linked): {len(skipped)}")
	print(f"Errors: {len(errors)}")
	print("=" * 50)

	return summary


def create_advance_payment_ledger_entry(journal_entry_name, advance_name, amount, company):
	"""
	Create Advance Payment Ledger Entry to link Journal Entry to Employee Advance.
	This updates the paid_amount in Employee Advance.
	"""
	# Get company currency
	currency = frappe.db.get_value("Company", company, "default_currency") or "QAR"

	# Check if entry already exists
	existing = frappe.db.exists(
		"Advance Payment Ledger Entry",
		{
			"voucher_type": "Journal Entry",
			"voucher_no": journal_entry_name,
			"against_voucher_type": "Employee Advance",
			"against_voucher_no": advance_name
		}
	)

	if existing:
		return existing

	# Create new entry
	aple = frappe.get_doc({
		"doctype": "Advance Payment Ledger Entry",
		"voucher_type": "Journal Entry",
		"voucher_no": journal_entry_name,
		"against_voucher_type": "Employee Advance",
		"against_voucher_no": advance_name,
		"amount": flt(amount),
		"base_amount": flt(amount),
		"currency": currency,
		"exchange_rate": 1,
		"event": "Submit"
	})
	aple.insert(ignore_permissions=True)

	return aple.name


@frappe.whitelist()
def preview_opening_je(journal_entry_name):
	"""
	Preview the employee entries in an opening Journal Entry
	without creating any documents.

	Args:
		journal_entry_name: e.g., "JV-2026-00110"

	Returns:
		dict: Preview of entries to be processed
	"""
	if not journal_entry_name:
		frappe.throw(_("Please provide a Journal Entry name"))

	je = frappe.get_doc("Journal Entry", journal_entry_name)

	entries = []
	total_amount = 0

	for row in je.accounts:
		if row.party_type != "Employee" or flt(row.debit) <= 0:
			continue

		employee = row.party
		amount = flt(row.debit)
		total_amount += amount

		# Get employee name
		employee_name = frappe.db.get_value("Employee", employee, "employee_name") or ""

		entries.append({
			"employee": employee,
			"employee_name": employee_name,
			"amount": amount,
			"account": row.account,
			"has_reference": bool(row.reference_type and row.reference_name),
			"existing_reference": row.reference_name if row.reference_name else None
		})

	return {
		"journal_entry": journal_entry_name,
		"company": je.company,
		"posting_date": str(je.posting_date),
		"is_opening": je.is_opening,
		"total_employees": len(entries),
		"total_amount": total_amount,
		"entries": entries
	}
