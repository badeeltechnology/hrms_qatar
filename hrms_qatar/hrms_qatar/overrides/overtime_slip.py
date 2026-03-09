# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt


class OvertimeSlipQatarMixin:
	"""
	Mixin for Overtime Slip to handle Qatar-specific overtime calculation:
	Uses total_working_days instead of payment_days for hourly rate calculation.
	"""

	def _calculate_component_based_hourly_rate(self, overtime_type, standard_working_hours):
		"""
		Override to use total_working_days instead of payment_days.

		This ensures overtime rate is calculated based on the full month's working days,
		not the employee's actual paid days (which excludes absences).
		"""
		from hrms.hr.doctype.salary_structure.salary_structure import get_assigned_salary_structure

		components = self.overtime_types[overtime_type]["components"] or []

		if not hasattr(self, "_cached_salary_slip"):
			salary_structure = get_assigned_salary_structure(self.employee, self.start_date)
			self._cached_salary_slip = self._make_salary_slip(salary_structure)

		if not components or not hasattr(self, "_cached_salary_slip"):
			return 0.0

		component_amount = sum(
			data.amount
			for data in self._cached_salary_slip.earnings
			if data.salary_component in components and not data.get("additional_salary", None)
		)

		# Use total_working_days instead of payment_days for Qatar
		working_days = max(self._cached_salary_slip.total_working_days, 1)
		applicable_daily_amount = component_amount / working_days

		return applicable_daily_amount / standard_working_hours
