// Copyright (c) 2024, Badeel Technology and contributors
// For license information, please see license.txt

frappe.query_reports["WPS"] = {
	onload: function(report) {
		report.page.add_inner_button(__("Download CSV"), function() {
			const filters = report.get_values();
			if (!filters.from_date || !filters.to_date) {
				frappe.msgprint(__("Please select From Date and To Date"));
				return;
			}
			const url = frappe.urllib.get_full_url(
				"/api/method/hrms_qatar.hrms_qatar.report.wps.wps.download_wps_csv?"
				+ "filters=" + encodeURIComponent(JSON.stringify(filters))
			);
			window.open(url);
		});
	},

	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.add_months(frappe.datetime.month_start(), -1)
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.add_days(frappe.datetime.month_start(), -1)
		},
		{
			fieldname: "wps_format",
			label: __("WPS Format"),
			fieldtype: "Select",
			options: "V1 - Simple\nV2 - Detailed",
			default: "V1 - Simple"
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department"
		},
		{
			fieldname: "bank",
			label: __("Bank"),
			fieldtype: "Link",
			options: "Bank"
		},
		{
			fieldname: "branch",
			label: __("Branch"),
			fieldtype: "Link",
			options: "Branch"
		},
		{
			fieldname: "salary_mode",
			label: __("Salary Mode"),
			fieldtype: "Select",
			options: "\nBank\nCash\nCheque"
		},
		{
			fieldname: "payroll_entry",
			label: __("Payroll Entry"),
			fieldtype: "MultiSelectList",
			get_data: function(txt) {
				const filters = {
					docstatus: 1,
					company: frappe.query_report.get_filter_value("company")
				};
				const from_date = frappe.query_report.get_filter_value("from_date");
				const to_date = frappe.query_report.get_filter_value("to_date");
				if (from_date) filters.start_date = [">=", from_date];
				if (to_date) filters.end_date = ["<=", to_date];
				return frappe.db.get_link_options("Payroll Entry", txt, filters);
			}
		}
	]
};
