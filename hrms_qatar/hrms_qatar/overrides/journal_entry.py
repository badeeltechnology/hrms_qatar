import frappe
from frappe.utils import flt


def update_vacation_salary_paid_amount(doc, method):
	"""Update Vacation Salary paid_amount when a linked Journal Entry is submitted/cancelled."""
	vacation_salary_name = get_linked_vacation_salary(doc)
	if not vacation_salary_name:
		return

	update_paid_amount(vacation_salary_name)


def get_linked_vacation_salary(doc):
	"""Check if this Journal Entry is a payment against a Vacation Salary."""
	cheque_no = doc.get("cheque_no")
	if not cheque_no or not cheque_no.startswith("HR-VSAL-"):
		return None

	if frappe.db.exists("Vacation Salary", cheque_no):
		return cheque_no

	return None


def update_paid_amount(vacation_salary_name):
	"""Calculate total paid amount from submitted Journal Entries for this Vacation Salary."""
	vsal = frappe.get_doc("Vacation Salary", vacation_salary_name)

	if vsal.docstatus != 1 or not vsal.pay_via_payment_entry:
		return

	# Sum debit amounts from submitted Journal Entries that reference this Vacation Salary
	# via cheque_no, on the payable account with the same employee as party
	paid_amount = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(jea.debit_in_account_currency), 0)
		FROM `tabJournal Entry Account` jea
		INNER JOIN `tabJournal Entry` je ON je.name = jea.parent
		WHERE je.cheque_no = %s
			AND je.docstatus = 1
			AND jea.account = %s
			AND jea.party_type = 'Employee'
			AND jea.party = %s
		""",
		(vacation_salary_name, vsal.payable_account, vsal.employee),
	)[0][0] or 0

	vsal.db_set("paid_amount", flt(paid_amount, vsal.precision("paid_amount")))
	vsal.set_status(update=True)
