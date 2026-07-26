"""
Fix Employee Advance return_amount not updating from salary deductions.

The custom PayrollEntryQatarMixin.make_accrual_jv_entry() was creating Journal Entry
rows for advance deductions without reference_type="Employee Advance", reference_name,
and is_advance="Yes". This meant no Advance Payment Ledger Entries were created, so
return_amount on Employee Advance was never updated.

This patch:
1. Finds all submitted Additional Salaries linked to Employee Advances
2. Traces them to Salary Slip → Payroll Entry → Journal Entry
3. Updates the JE Account rows with proper Employee Advance references
4. Creates the missing Advance Payment Ledger Entries directly (without reposting GL/PLE)
5. Updates return_amount on affected Employee Advances via set_total_advance_paid()
"""

import frappe
from frappe.utils import flt


def execute():
	additional_salaries = frappe.db.sql(
		"""
		SELECT
			ads.name as additional_salary,
			ads.employee,
			ads.ref_docname as employee_advance,
			ads.amount,
			ads.company,
			sd.parent as salary_slip
		FROM `tabAdditional Salary` ads
		INNER JOIN `tabSalary Detail` sd ON sd.additional_salary = ads.name AND sd.docstatus = 1
		INNER JOIN `tabSalary Slip` ss ON ss.name = sd.parent AND ss.docstatus = 1
		WHERE ads.docstatus = 1
			AND ads.ref_doctype = 'Employee Advance'
			AND ads.ref_docname IS NOT NULL
			AND ads.ref_docname != ''
		ORDER BY ads.employee, ss.payroll_entry
		""",
		as_dict=True,
	)

	if not additional_salaries:
		return

	affected_advances = set()
	# Track which JE Account rows have already been assigned to avoid double-assignment
	# when multiple advances exist for the same employee in the same payroll
	assigned_jea_rows = set()

	for ads in additional_salaries:
		payroll_entry = frappe.db.get_value(
			"Salary Slip", ads.salary_slip, "payroll_entry"
		)
		if not payroll_entry:
			continue

		advance_account = frappe.db.get_value(
			"Employee Advance", ads.employee_advance, "advance_account"
		)
		if not advance_account:
			continue

		# Find the accrual Journal Entries for this payroll entry
		journal_entries = frappe.db.sql(
			"""
			SELECT DISTINCT je.name
			FROM `tabJournal Entry` je
			INNER JOIN `tabJournal Entry Account` jea ON jea.parent = je.name
			WHERE je.docstatus = 1
				AND je.voucher_type = 'Journal Entry'
				AND jea.reference_type = 'Payroll Entry'
				AND jea.reference_name = %(payroll_entry)s
			""",
			{"payroll_entry": payroll_entry},
			as_dict=True,
		)

		if not journal_entries:
			continue

		matched = False
		for je in journal_entries:
			if matched:
				break

			# Find JE Account rows that credit the advance account for this employee
			# but don't have the Employee Advance reference yet
			jea_rows = frappe.db.sql(
				"""
				SELECT name, credit_in_account_currency
				FROM `tabJournal Entry Account`
				WHERE parent = %(je)s
					AND account = %(account)s
					AND party_type = 'Employee'
					AND party = %(employee)s
					AND credit_in_account_currency > 0
					AND (
						reference_type IS NULL
						OR reference_type = ''
						OR reference_type = 'Payroll Entry'
					)
					AND (is_advance IS NULL OR is_advance = '' OR is_advance = 'No')
				ORDER BY credit_in_account_currency
				""",
				{
					"je": je.name,
					"account": advance_account,
					"employee": ads.employee,
				},
				as_dict=True,
			)

			if not jea_rows:
				continue

			# Filter out already-assigned rows
			available_rows = [r for r in jea_rows if r.name not in assigned_jea_rows]
			if not available_rows:
				continue

			# Match by amount first, then fallback to first available
			target_row = None
			for row in available_rows:
				if flt(row.credit_in_account_currency) == flt(ads.amount):
					target_row = row
					break

			if not target_row:
				target_row = available_rows[0]

			# Step 1: Update the JE Account row with Employee Advance reference
			frappe.db.set_value(
				"Journal Entry Account",
				target_row.name,
				{
					"reference_type": "Employee Advance",
					"reference_name": ads.employee_advance,
					"is_advance": "Yes",
				},
				update_modified=False,
			)

			# Step 2: Check if APLE already exists for this combination
			existing_aple = frappe.db.exists(
				"Advance Payment Ledger Entry",
				{
					"voucher_type": "Journal Entry",
					"voucher_no": je.name,
					"against_voucher_type": "Employee Advance",
					"against_voucher_no": ads.employee_advance,
					"delinked": 0,
				},
			)

			if not existing_aple:
				# Step 3: Create missing APLE directly
				amount = flt(target_row.credit_in_account_currency)
				# For Receivable accounts, credit = negative amount in APLE
				aple = frappe.get_doc(
					{
						"doctype": "Advance Payment Ledger Entry",
						"company": ads.company,
						"voucher_type": "Journal Entry",
						"voucher_no": je.name,
						"voucher_detail_no": target_row.name,
						"against_voucher_type": "Employee Advance",
						"against_voucher_no": ads.employee_advance,
						"amount": -amount,
						"base_amount": -amount,
						"currency": frappe.db.get_value("Company", ads.company, "default_currency"),
						"event": "Submit",
						"exchange_rate": 1.0,
						"delinked": 0,
					}
				)
				aple.flags.ignore_permissions = True
				aple.flags.update_outstanding = "No"
				aple.submit()

			assigned_jea_rows.add(target_row.name)
			affected_advances.add(ads.employee_advance)
			matched = True

	if not affected_advances:
		return

	# Step 4: Update return_amount on affected Employee Advances
	for advance_name in affected_advances:
		try:
			advance_doc = frappe.get_doc("Employee Advance", advance_name)
			advance_doc.set_total_advance_paid()
		except Exception:
			frappe.log_error(
				f"Failed to update return_amount for Employee Advance {advance_name}",
				"Fix Employee Advance Return Amount",
			)

	frappe.db.commit()
