# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

"""Record past tickets so entitlements start from the right date.

Every approved, submitted Vacation Request marked "Air Ticket: Provided" or "One Way" becomes a
booked Air Ticket on the vacation's start date. Booking details and cost are left blank; HR can
open any of them and add details by amending. Runs once and skips vacations that already have a
ticket.
"""

import frappe


def execute():
	if not frappe.db.table_exists("Air Ticket"):
		return

	requests = frappe.get_all(
		"Vacation Request",
		filters={"docstatus": 1, "status": "Approved", "air_ticket": ["in", ["Provided", "One Way"]]},
		fields=["name", "employee", "company", "from_date", "to_date", "air_ticket", "from_airport", "to_airport"],
		order_by="from_date asc",
	)

	frappe.flags.mute_messages = True
	try:
		for vr in requests:
			if frappe.db.exists("Air Ticket", {"vacation_request": vr.name, "docstatus": ["<", 2]}):
				continue
			if not frappe.db.exists("Employee", vr.employee):
				continue
			ticket = frappe.new_doc("Air Ticket")
			ticket.update(
				{
					"employee": vr.employee,
					"company": vr.company,
					"vacation_request": vr.name,
					"purpose": "Annual Vacation",
					"counts_against_entitlement": 1,
					"ticket_type": "One Way" if vr.air_ticket == "One Way" else "Return",
					"from_airport": vr.from_airport or "DOH",
					"to_airport": vr.to_airport,
					"departure_date": vr.from_date,
					"return_date": vr.to_date if vr.air_ticket != "One Way" else None,
					"remarks": "Recorded from Vacation Request history when Air Ticket records were introduced.",
				}
			)
			ticket.flags.ignore_permissions = True
			ticket.insert()
			ticket.submit()
	finally:
		frappe.flags.mute_messages = False
