// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vacation Request", {
	setup: function (frm) {
		frm.set_query("leave_approver", function () {
			return {
				query: "hrms.hr.doctype.department_approver.department_approver.get_approvers",
				filters: {
					employee: frm.doc.employee,
					doctype: "Leave Application",
				},
			};
		});
		frm.set_query("employee", erpnext.queries.employee);

		frm.set_query("leave_type", "leave_details", function () {
			return {
				filters: {
					docstatus: 0,
				},
			};
		});
	},

	onload: function (frm) {
		if (!frm.doc.posting_date) {
			frm.set_value("posting_date", frappe.datetime.get_today());
		}
	},

	refresh: function (frm) {
		frm.trigger("set_employee");
		if (frm.doc.docstatus === 0 && frm.doc.employee) {
			frm.trigger("make_dashboard");
		}

		// Add refresh document status button
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Refresh Document Status"), function () {
				frm.trigger("fetch_document_expiry_status");
			});
		}

		// Show warning if any documents are expiring
		frm.trigger("show_document_expiry_warning");
	},

	make_dashboard: function (frm) {
		if (!frm.doc.employee) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.vacation_request.vacation_request.get_employee_leave_balance",
			args: {
				employee: frm.doc.employee,
				date: frm.doc.from_date || frm.doc.posting_date,
			},
			callback: function (r) {
				if (!r.exc && r.message && r.message.leave_allocation) {
					frm.leave_details = r.message.leave_allocation;
					frm.lwps = r.message.lwps || [];
					frm.trigger("render_leave_balance");
				}
			},
		});
	},

	render_leave_balance: function (frm) {
		const data = frm.leave_details;
		if (!data || jQuery.isEmptyObject(data)) {
			frm.set_df_property("leave_balance_html", "options",
				`<p class="text-muted">${__("No leaves have been allocated.")}</p>`
			);
			return;
		}

		let html = `
			<table class="table table-bordered small">
				<thead>
					<tr>
						<th style="width: 20%">${__("Leave Type")}</th>
						<th style="width: 16%" class="text-right">${__("Total Allocated")}</th>
						<th style="width: 16%" class="text-right">${__("Expired")}</th>
						<th style="width: 16%" class="text-right">${__("Used")}</th>
						<th style="width: 16%" class="text-right">${__("Pending")}</th>
						<th style="width: 16%" class="text-right">${__("Available")}</th>
					</tr>
				</thead>
				<tbody>
		`;

		for (const [key, value] of Object.entries(data)) {
			const color = cint(value.remaining_leaves) > 0 ? "green" : "red";
			html += `
				<tr>
					<td>${key}</td>
					<td class="text-right">${value.total_leaves}</td>
					<td class="text-right">${value.expired_leaves}</td>
					<td class="text-right">${value.leaves_taken}</td>
					<td class="text-right">${value.leaves_pending_approval}</td>
					<td class="text-right" style="color: ${color}">${value.remaining_leaves}</td>
				</tr>
			`;
		}

		html += `</tbody></table>`;
		frm.set_df_property("leave_balance_html", "options", html);
	},

	async set_employee(frm) {
		if (frm.doc.employee) return;

		const employee = await hrms.get_current_employee(frm);
		if (employee) {
			frm.set_value("employee", employee);
		}
	},

	employee: function (frm) {
		frm.trigger("make_dashboard");
		frm.trigger("set_leave_approver");
		frm.trigger("fetch_document_expiry_status");
		frm.trigger("fetch_last_rejoining_date");
	},

	fetch_last_rejoining_date: function (frm) {
		if (!frm.doc.employee) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_last_rejoining_date",
			args: {
				employee: frm.doc.employee,
			},
			callback: function (r) {
				if (r && r.message) {
					frm.set_value("last_rejoining_date", r.message);
				} else {
					frm.set_value("last_rejoining_date", null);
				}
			},
		});
	},

	leave_approver: function (frm) {
		if (frm.doc.leave_approver) {
			frm.set_value("leave_approver_name", frappe.user.full_name(frm.doc.leave_approver));
		}
	},

	from_date: function (frm) {
		frm.trigger("validate_dates");
		frm.trigger("make_dashboard");
		frm.trigger("calculate_total_days");
		frm.trigger("auto_fill_first_row_from_date");
	},

	auto_fill_first_row_from_date: function (frm) {
		if (!frm.doc.from_date) return;

		const items = frm.doc.leave_details || [];
		if (items.length > 0) {
			const first_row = items[0];
			// Auto-fill if first row's from_date is empty
			if (!first_row.from_date) {
				frappe.model.set_value(first_row.doctype, first_row.name, "from_date", frm.doc.from_date);
			}
		}
	},

	to_date: function (frm) {
		frm.trigger("validate_dates");
		frm.trigger("make_dashboard");
		frm.trigger("calculate_total_days");
		frm.trigger("fetch_document_expiry_status");
		frm.trigger("set_expected_rejoining_date");
	},

	set_expected_rejoining_date: function (frm) {
		if (frm.doc.to_date) {
			const expected_date = frappe.datetime.add_days(frm.doc.to_date, 1);
			frm.set_value("expected_rejoining_date", expected_date);
		} else {
			frm.set_value("expected_rejoining_date", null);
		}
	},

	fetch_document_expiry_status: function (frm) {
		if (!frm.doc.employee || !frm.doc.to_date) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.vacation_request.vacation_request.get_document_expiry_status",
			args: {
				employee: frm.doc.employee,
				to_date: frm.doc.to_date,
			},
			callback: function (r) {
				if (r && r.message) {
					// Clear existing rows
					frm.clear_table("document_status");

					// Add new rows
					r.message.forEach(function (doc) {
						let row = frm.add_child("document_status");
						row.document_name = doc.document_name;
						row.expiry_date = doc.expiry_date;
						row.status = doc.status;
						row.remarks = doc.remarks;
					});

					frm.refresh_field("document_status");
					frm.trigger("show_document_expiry_warning");
				}
			},
		});
	},

	show_document_expiry_warning: function (frm) {
		const documents = frm.doc.document_status || [];
		const expiring = documents.filter(d => d.status === "Expiring Soon");
		const expired = documents.filter(d => d.status === "Expired");

		if (expired.length > 0 || expiring.length > 0) {
			let message = "";
			if (expired.length > 0) {
				message += `<strong style="color: red;">${__("Expired Documents:")}</strong> ${expired.map(d => d.document_name).join(", ")}<br>`;
			}
			if (expiring.length > 0) {
				message += `<strong style="color: orange;">${__("Expiring Soon:")}</strong> ${expiring.map(d => d.document_name).join(", ")}`;
			}
			frm.dashboard.set_headline_alert(message);
		} else {
			frm.dashboard.clear_headline();
		}
	},

	validate_dates: function (frm) {
		if (!frm.doc.from_date || !frm.doc.to_date) return;

		if (frm.doc.to_date < frm.doc.from_date) {
			frappe.msgprint(__("To Date cannot be before From Date"));
			frm.set_value("to_date", frm.doc.from_date);
		}
	},

	calculate_total_days: function (frm) {
		let total = 0;
		(frm.doc.leave_details || []).forEach(function (row) {
			total += flt(row.days);
		});
		frm.set_value("total_days", total);
	},

	set_leave_approver: function (frm) {
		if (frm.doc.employee) {
			return frappe.call({
				method: "hrms.hr.doctype.leave_application.leave_application.get_leave_approver",
				args: {
					employee: frm.doc.employee,
				},
				callback: function (r) {
					if (r && r.message) {
						frm.set_value("leave_approver", r.message);
					}
				},
			});
		}
	},
});

// Child table events
frappe.ui.form.on("Vacation Leave Detail", {
	leave_details_add: function (frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const items = frm.doc.leave_details || [];

		if (items.length === 1) {
			// First row - set from_date from parent
			if (frm.doc.from_date) {
				frappe.model.set_value(cdt, cdn, "from_date", frm.doc.from_date);
			}
		} else {
			// Subsequent rows - set from_date = previous row's to_date + 1
			const prev_row = items[items.length - 2];
			if (prev_row && prev_row.to_date) {
				const next_date = frappe.datetime.add_days(prev_row.to_date, 1);
				frappe.model.set_value(cdt, cdn, "from_date", next_date);
			}
		}
	},

	leave_type: function (frm, cdt, cdn) {
		calculate_row_days(frm, cdt, cdn);
	},

	from_date: function (frm, cdt, cdn) {
		validate_row_dates(frm, cdt, cdn);
		calculate_row_days(frm, cdt, cdn);
	},

	to_date: function (frm, cdt, cdn) {
		validate_row_dates(frm, cdt, cdn);
		calculate_row_days(frm, cdt, cdn);
		// Auto-fill next row's from_date if exists
		auto_fill_next_row_from_date(frm, cdt, cdn);
	},

	leave_details_remove: function (frm) {
		frm.trigger("calculate_total_days");
	},
});

function validate_row_dates(frm, cdt, cdn) {
	const row = locals[cdt][cdn];

	if (row.from_date && row.to_date && row.to_date < row.from_date) {
		frappe.msgprint(__("Row {0}: To Date cannot be before From Date", [row.idx]));
		frappe.model.set_value(cdt, cdn, "to_date", row.from_date);
	}
}

function calculate_row_days(frm, cdt, cdn) {
	const row = locals[cdt][cdn];

	if (!row.leave_type || !row.from_date || !row.to_date || !frm.doc.employee) {
		return;
	}

	frappe.call({
		method: "hrms_qatar.hrms_qatar.doctype.vacation_request.vacation_request.calculate_leave_days",
		args: {
			employee: frm.doc.employee,
			leave_type: row.leave_type,
			from_date: row.from_date,
			to_date: row.to_date,
		},
		callback: function (r) {
			if (r && r.message) {
				frappe.model.set_value(cdt, cdn, "days", r.message.days);
				frappe.model.set_value(cdt, cdn, "leave_balance", r.message.balance);
				frm.trigger("calculate_total_days");
			}
		},
	});
}

function auto_fill_next_row_from_date(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const items = frm.doc.leave_details || [];

	// Find current row index
	const current_idx = items.findIndex(item => item.name === row.name);

	// If there's a next row and current row has to_date, auto-fill next row's from_date
	if (current_idx >= 0 && current_idx < items.length - 1 && row.to_date) {
		const next_row = items[current_idx + 1];
		if (next_row && !next_row.from_date) {
			const next_date = frappe.datetime.add_days(row.to_date, 1);
			frappe.model.set_value(next_row.doctype, next_row.name, "from_date", next_date);
		}
	}
}
