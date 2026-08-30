# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ApprovalFlow(Document):
	def validate(self):
		self.validate_levels()
		self.validate_approvers()

	def validate_levels(self):
		if not self.levels:
			frappe.throw(_("Please add at least one approval level"))

		for i, row in enumerate(self.levels):
			row.level = i + 1

	def validate_approvers(self):
		for row in self.levels:
			if not frappe.db.get_value("User", row.approver, "enabled"):
				frappe.throw(
					_("Row {0}: Approver {1} is not an active user").format(
						row.idx, frappe.bold(row.approver)
					)
				)

	def on_update(self):
		frappe.cache.delete_key("approval_flow_" + self.name)
