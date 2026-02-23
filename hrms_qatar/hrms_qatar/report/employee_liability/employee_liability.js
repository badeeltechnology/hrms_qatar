// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.query_reports["Employee Liability"] = {
	onload: function (report) {
		report.page.add_inner_button(__("PDF"), function () {
			const filters = report.get_values();
			if (!filters.employee) {
				frappe.msgprint(__("Please select an Employee to generate PDF"));
				return;
			}
			const url = frappe.urllib.get_full_url(
				"/api/method/hrms_qatar.hrms_qatar.report.employee_liability.employee_liability.download_pdf?"
				+ "filters=" + encodeURIComponent(JSON.stringify(filters))
			);
			window.open(url);
		});

		report.page.add_inner_button(__("Print"), function () {
			const filters = report.get_values();
			if (!filters.employee) {
				frappe.msgprint(__("Please select an Employee to print"));
				return;
			}
			frappe.call({
				method: "hrms_qatar.hrms_qatar.report.employee_liability.employee_liability.get_print_html",
				args: { filters: filters },
				callback: function (r) {
					if (r.message) {
						const w = window.open();
						w.document.write(r.message);
						w.document.close();
						setTimeout(() => w.print(), 500);
					}
				},
			});
		});
	},

	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "as_of_date",
			label: __("As of Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			description: __("Calculate liability as of this date (for accruals)"),
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
			get_query: function () {
				const company = frappe.query_report.get_filter_value("company");
				return {
					filters: {
						company: company,
					},
				};
			},
		},
		{
			fieldname: "employee",
			label: __("Employee"),
			fieldtype: "Link",
			options: "Employee",
			get_query: function () {
				const company = frappe.query_report.get_filter_value("company");
				const department = frappe.query_report.get_filter_value("department");
				const filters = { status: "Active" };

				if (company) filters.company = company;
				if (department) filters.department = department;

				return { filters };
			},
		},
	],

	formatter: function (value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);

		if (!data) return value;

		// Handle total row styling
		if (data.is_total_row) {
			const currency_fields = ["leave_salary_amount", "gratuity_amount", "total_advances", "total_liability"];
			if (currency_fields.includes(column.fieldname) && data[column.fieldname]) {
				const amount = data[column.fieldname];
				const formatted_number = amount.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
				const display_value = "QR " + formatted_number;
				return `<span style="font-weight: bold; font-size: 13px;">${display_value}</span>`;
			}
			return value;
		}

		// Highlight total liability column
		// Green: liability < advances (employee owes company)
		// Red: liability >= advances (company owes employee)
		if (column.fieldname === "total_liability" && data.total_liability) {
			const liability = data.total_liability;
			const advances = data.total_advances || 0;
			// Format currency value with 2 decimal places
			const formatted_number = liability.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
			const display_value = "QR " + formatted_number;
			if (liability < advances) {
				// Green - liability less than advances
				return `<span style="background-color: #388e3c; color: white; padding: 4px 10px; border-radius: 4px; font-weight: bold;">${display_value}</span>`;
			} else {
				// Red - liability more than or equal to advances
				return `<span style="background-color: #c62828; color: white; padding: 4px 10px; border-radius: 4px; font-weight: bold;">${display_value}</span>`;
			}
		}

		// Highlight advances column
		if (column.fieldname === "total_advances") {
			if (data.total_advances > 0) {
				const formatted_number = data.total_advances.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
				const display_value = "QR " + formatted_number;
				return `<span style="background-color: #f57c00; color: white; padding: 4px 10px; border-radius: 4px; font-weight: bold;">${display_value}</span>`;
			}
			return value;
		}

		// Years of service formatting
		if (column.fieldname === "years_of_service") {
			const years = data.years_of_service || 0;
			if (years >= 5) {
				return `<span style="color: #1976d2; font-weight: bold;">${value}</span>`;
			}
		}

		// Leave balance formatting
		if (column.fieldname === "leave_balance") {
			const balance = data.leave_balance || 0;
			if (balance > 30) {
				return `<span style="color: #c62828; font-weight: bold;">${value}</span>`;
			} else if (balance > 15) {
				return `<span style="color: #f57c00; font-weight: bold;">${value}</span>`;
			}
		}

		return value;
	},
};
