# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _


class OvertimeSlipQatarMixin:
	"""
	Mixin for Overtime Slip to handle Qatar-specific overtime calculation:
	Uses configurable days divisor method from Overtime Type.
	"""

	def _calculate_component_based_hourly_rate(self, overtime_type, standard_working_hours):
		"""
		Override to use configurable days divisor method.

		The divisor method is configured per Overtime Type:
		- Payment Days: Uses actual paid days (excludes absences)
		- Total Working Days: Uses full month's working days
		- Fixed 30 Days: Uses fixed 30 days (Qatar standard)
		"""
		from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import get_assigned_salary_structure

		components = self.overtime_types[overtime_type]["components"] or []

		if not hasattr(self, "_cached_salary_slip"):
			salary_structure = get_assigned_salary_structure(self.employee, self.start_date)
			if not salary_structure:
				frappe.throw(
					_("No active Salary Structure Assignment found for Employee {0} on {1}").format(
						self.employee, self.start_date
					)
				)
			self._cached_salary_slip = self._make_salary_slip(salary_structure)

		if not components or not hasattr(self, "_cached_salary_slip"):
			return 0.0

		component_amount = sum(
			data.amount
			for data in self._cached_salary_slip.earnings
			if data.salary_component in components and not data.get("additional_salary", None)
		)

		# Get days divisor based on configured method
		days_divisor = self._get_days_divisor(overtime_type)
		applicable_daily_amount = component_amount / days_divisor

		return applicable_daily_amount / standard_working_hours

	def _get_days_divisor(self, overtime_type):
		"""Get the days divisor based on the configured method in Overtime Type."""
		divisor_method = self.overtime_types[overtime_type].get("custom_days_divisor_method", "Fixed 30 Days")

		if divisor_method == "Payment Days":
			return max(self._cached_salary_slip.payment_days, 1)
		elif divisor_method == "Total Working Days":
			return max(self._cached_salary_slip.total_working_days, 1)
		else:  # Fixed 30 Days (default)
			return 30
