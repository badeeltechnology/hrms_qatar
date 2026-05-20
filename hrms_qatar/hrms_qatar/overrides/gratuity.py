# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _, bold
from frappe.utils import flt, get_datetime, getdate


class GratuityQatarMixin:
	"""Mixin to support custom_gratuity_start_date on Gratuity.

	When an employee has custom_gratuity_start_date set (meaning gratuity was
	previously paid up to that date), the calculation works as:
	- current_work_experience: total years from date_of_joining -> relieving_date (for slab selection)
	- custom_gratuity_years: years from custom_gratuity_start_date -> relieving_date (for amount multiplication)
	"""

	def validate(self):
		super().validate()
		self._recalculate_for_gratuity_start_date()

	def _recalculate_for_gratuity_start_date(self):
		if not self.custom_gratuity_start_date:
			self.custom_gratuity_years = 0
			return

		relieving_date = frappe.db.get_value("Employee", self.employee, "relieving_date")
		if not relieving_date:
			return

		gratuity_days = (get_datetime(relieving_date) - get_datetime(self.custom_gratuity_start_date)).days
		total_working_days_per_year = self.gratuity_settings.total_working_days_per_year or 365
		gratuity_years = flt(gratuity_days / total_working_days_per_year, self.precision("current_work_experience"))

		self.custom_gratuity_years = gratuity_years

		# Recalculate amount using gratuity_years as multiplier
		# but with the slab determined by total experience (current_work_experience)
		self.amount = self._calculate_amount_with_gratuity_years(
			total_experience=self.current_work_experience,
			gratuity_years=gratuity_years,
		)

	def _calculate_amount_with_gratuity_years(self, total_experience, gratuity_years):
		total_component_amount = self.get_total_component_amount()
		calculate_amount_based_on = self.gratuity_settings.calculate_gratuity_amount_based_on
		slabs = self.get_gratuity_rule_slabs()

		gratuity_amount = 0
		slab_found = False

		if calculate_amount_based_on == "Current Slab":
			# Find slab using total_experience, multiply using gratuity_years
			for slab in slabs:
				if self._is_experience_within_slab(slab, total_experience):
					gratuity_amount = (
						total_component_amount * gratuity_years * slab.fraction_of_applicable_earnings
					)
					if slab.fraction_of_applicable_earnings:
						slab_found = True
					break

		elif calculate_amount_based_on == "Sum of all previous slabs":
			# Determine which slab the gratuity_start_date falls into based on total experience
			# and calculate only for the remaining gratuity_years
			years_before_start = total_experience - gratuity_years
			years_left = gratuity_years

			for slab in slabs:
				if slab.to_year == 0 and slab.from_year == 0:
					gratuity_amount += (
						years_left * total_component_amount * slab.fraction_of_applicable_earnings
					)
					slab_found = True
					break

				slab_start = slab.from_year
				slab_end = slab.to_year

				# Skip slabs entirely before the gratuity start point
				if slab_end <= years_before_start:
					continue

				# Calculate effective range within this slab
				effective_start = max(slab_start, years_before_start)
				effective_end = min(slab_end, total_experience) if slab_end != 0 else total_experience
				years_in_slab = effective_end - effective_start

				if years_in_slab > 0:
					gratuity_amount += (
						years_in_slab * total_component_amount * slab.fraction_of_applicable_earnings
					)
					years_left -= years_in_slab
					slab_found = True

				if years_left <= 0:
					break

		if not slab_found:
			frappe.throw(
				_(
					"No applicable slab found for the calculation of gratuity amount as per the Gratuity Rule: {0}"
				).format(bold(self.gratuity_rule))
			)

		return flt(gratuity_amount, self.precision("amount"))
