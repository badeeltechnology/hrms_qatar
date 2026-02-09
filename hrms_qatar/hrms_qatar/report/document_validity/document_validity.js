// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.query_reports["Document Validity"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
		},
		{
			fieldname: "employee",
			label: __("Employee"),
			fieldtype: "Link",
			options: "Employee",
			get_query: function () {
				return {
					filters: {
						status: "Active",
					},
				};
			},
		},
		{
			fieldname: "document_type",
			label: __("Document Type"),
			fieldtype: "Select",
			options: "",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nExpired\nCritical\nWarning\nValid\nNo Date",
			on_change: function () {
				frappe.query_report.refresh();
			},
		},
	],

	formatter: function (value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);

		if (!data) return value;

		// Status badge column
		if (column.fieldname === "status" && data.status) {
			const statusStyles = {
				Expired:
					"background-color: #d32f2f; color: white; padding: 4px 12px; border-radius: 12px; font-weight: bold; font-size: 11px;",
				Critical:
					"background-color: #ff5722; color: white; padding: 4px 12px; border-radius: 12px; font-weight: bold; font-size: 11px;",
				Warning:
					"background-color: #ffc107; color: #000; padding: 4px 12px; border-radius: 12px; font-weight: bold; font-size: 11px;",
				Valid:
					"background-color: #4caf50; color: white; padding: 4px 12px; border-radius: 12px; font-weight: bold; font-size: 11px;",
				"No Date":
					"background-color: #9e9e9e; color: white; padding: 4px 12px; border-radius: 12px; font-weight: bold; font-size: 11px;",
			};
			const style = statusStyles[data.status] || "";
			return `<span style="${style}">${data.status}</span>`;
		}

		// Days remaining column
		if (column.fieldname === "days_remaining") {
			const days = data.days_remaining;
			if (days === null || days === undefined) return value;

			const dangerDays = data.danger_days || 7;
			const warningDays = data.warning_days || 30;

			if (days < 0) {
				return `<span style="background-color: #d32f2f; color: #fff; padding: 3px 8px; border-radius: 4px; font-weight: bold;">${days}</span>`;
			} else if (days <= dangerDays) {
				return `<span style="background-color: #ff5722; color: #fff; padding: 3px 8px; border-radius: 4px; font-weight: bold;">${days}</span>`;
			} else if (days <= warningDays) {
				return `<span style="background-color: #ffc107; color: #000; padding: 3px 8px; border-radius: 4px; font-weight: bold;">${days}</span>`;
			} else {
				return `<span style="color: #4caf50; font-weight: bold;">${days}</span>`;
			}
		}

		// Expiry date column
		if (column.fieldname === "expiry_date" && data.expiry_date) {
			const days = data.days_remaining;
			if (days === null || days === undefined) return value;

			const dangerDays = data.danger_days || 7;
			const warningDays = data.warning_days || 30;

			if (days < 0) {
				return `<span style="color: #d32f2f; font-weight: bold;">${value}</span>`;
			} else if (days <= dangerDays) {
				return `<span style="color: #ff5722; font-weight: bold;">${value}</span>`;
			} else if (days <= warningDays) {
				return `<span style="color: #ffc107; font-weight: bold;">${value}</span>`;
			}
		}

		return value;
	},

	onload: function (report) {
		// Load document types for filter
		frappe.call({
			method: "hrms_qatar.hrms_qatar.report.document_validity.document_validity.get_document_types",
			callback: function (r) {
				if (r.message) {
					const options = ["", ...r.message];
					const filter = frappe.query_report.get_filter("document_type");
					if (filter) {
						filter.df.options = options.join("\n");
						filter.refresh();
					}
				}
			},
		});
	},
};
