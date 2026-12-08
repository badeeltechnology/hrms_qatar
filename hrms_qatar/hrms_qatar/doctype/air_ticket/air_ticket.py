# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, getdate

from hrms_qatar.hrms_qatar.utils.air_ticket import get_ticket_entitlement


class AirTicket(Document):
	def validate(self):
		self.validate_dates()
		self.set_currency()
		self.set_entitlement()
		self.warn_entitlement()
		self.warn_duplicate_for_vacation()
		self.set_status()

	def before_submit(self):
		self.set_status()

	def on_submit(self):
		self.db_set("status", "Booked")

	def on_cancel(self):
		self.db_set("status", "Cancelled")

	def validate_dates(self):
		if self.ticket_type == "Return" and self.return_date and self.departure_date:
			if getdate(self.return_date) < getdate(self.departure_date):
				frappe.throw(_("Return Date cannot be before Departure Date"))
		if self.ticket_type == "One Way":
			self.return_date = None

	def set_currency(self):
		if not self.currency and self.company:
			self.currency = frappe.get_cached_value("Company", self.company, "default_currency")

	def set_entitlement(self):
		if not (self.employee and self.departure_date):
			return
		ent = get_ticket_entitlement(self.employee, self.departure_date, exclude=self.name)
		self.matched_rule = ent.rule
		self.entitlement_months = ent.months
		self.last_ticket_date = ent.cycle_start
		self.entitled_from = ent.entitled_from
		self.max_ticket_cost = ent.max_ticket_cost
		if not self.counts_against_entitlement:
			self.entitlement_status = "Not Counted"
		elif ent.status == "Not Due":
			self.entitlement_status = "Early"
		else:
			self.entitlement_status = ent.status

	def warn_entitlement(self):
		"""Warn, never block: HR can still issue a ticket early (e.g. emergency)."""
		if self.entitlement_status == "Early":
			frappe.msgprint(
				_("{0} is entitled to the next ticket from {1}. This ticket is early.").format(
					frappe.bold(self.employee_name or self.employee), formatdate(self.entitled_from)
				),
				title=_("Before Entitlement"),
				indicator="orange",
			)
		elif self.entitlement_status == "Not Eligible":
			frappe.msgprint(
				_("{0} is marked as not eligible for air tickets on the Employee record.").format(
					frappe.bold(self.employee_name or self.employee)
				),
				title=_("Not Eligible"),
				indicator="orange",
			)
		if self.max_ticket_cost and flt(self.ticket_cost) > flt(self.max_ticket_cost):
			frappe.msgprint(
				_("Ticket cost {0} is above the rule limit of {1}.").format(
					frappe.format(self.ticket_cost, {"fieldtype": "Currency", "options": self.currency}),
					frappe.format(self.max_ticket_cost, {"fieldtype": "Currency", "options": self.currency}),
				),
				title=_("Above Limit"),
				indicator="orange",
			)

	def warn_duplicate_for_vacation(self):
		if not self.vacation_request:
			return
		other = frappe.db.get_value(
			"Air Ticket",
			{"vacation_request": self.vacation_request, "docstatus": ["<", 2], "name": ["!=", self.name]},
			"name",
		)
		if other:
			frappe.msgprint(
				_("Air Ticket {0} already exists for Vacation Request {1}.").format(
					frappe.bold(other), frappe.bold(self.vacation_request)
				),
				indicator="orange",
			)

	def set_status(self):
		self.status = {0: "Draft", 1: "Booked", 2: "Cancelled"}[self.docstatus or 0]


def make_air_ticket_from_vacation_request(vacation_request):
	"""Draft Air Ticket for an approved Vacation Request that includes a ticket.

	HR completes the booking details (airline, PNR, ticket number, cost) and submits it.
	"""
	vr = vacation_request
	if vr.air_ticket not in ("Provided", "One Way"):
		return None
	if frappe.db.exists("Air Ticket", {"vacation_request": vr.name, "docstatus": ["<", 2]}):
		return None

	home_airport = frappe.db.get_value("Employee", vr.employee, "home_airport")
	ticket = frappe.new_doc("Air Ticket")
	ticket.update(
		{
			"employee": vr.employee,
			"company": vr.company,
			"vacation_request": vr.name,
			"purpose": "Annual Vacation",
			"ticket_type": "One Way" if vr.air_ticket == "One Way" else "Return",
			"from_airport": vr.from_airport or "DOH",
			"to_airport": vr.to_airport or home_airport,
			"departure_date": vr.from_date,
			"return_date": vr.to_date if vr.air_ticket != "One Way" else None,
		}
	)
	ticket.flags.ignore_permissions = True
	ticket.flags.ignore_mandatory = True
	ticket.insert()
	return ticket.name
