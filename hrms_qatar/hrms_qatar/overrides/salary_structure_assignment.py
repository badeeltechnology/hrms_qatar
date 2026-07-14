# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt


class SalaryStructureAssignmentQatarMixin:
	def _get_component_eval_context(self):
		data = super()._get_component_eval_context()
		data.setdefault("custom_annual_leave_days", 0)
		return data
