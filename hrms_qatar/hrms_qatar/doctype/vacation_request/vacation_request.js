// Copyright (c) 2025, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vacation Request", {
	setup(frm) {
		frm.set_query("leave_approver", () => ({
			query: "hrms.hr.doctype.department_approver.department_approver.get_approvers",
			filters: { employee: frm.doc.employee, doctype: "Leave Application" },
		}));
		frm.set_query("employee", erpnext.queries.employee);
		frm.set_query("leave_type", "leave_details", () => ({ filters: { docstatus: 0 } }));
	},

	onload(frm) {
		if (!frm.doc.posting_date) {
			frm.set_value("posting_date", frappe.datetime.get_today());
		}
	},

	refresh(frm) {
		frm.trigger("set_employee");
		if (frm.doc.employee) {
			frm.trigger("make_dashboard");
		}
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Refresh Document Status"), () => frm.trigger("fetch_document_expiry_status"));
		}
		frm.trigger("show_document_expiry_warning");

		// Custom approval UI
		if (window.ApprovalUI) {
			ApprovalUI.on_refresh(frm);
		}
	},

	make_dashboard(frm) {
		if (!frm.doc.employee) return;
		frm.trigger("show_air_ticket_entitlement");

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.vacation_request.vacation_request.get_employee_leave_balance",
			args: { employee: frm.doc.employee, date: frm.doc.from_date || frm.doc.posting_date },
			callback(r) {
				if (r?.message?.leave_allocation) {
					frm.leave_details = r.message.leave_allocation;
					frm.trigger("render_leave_balance");
				}
			},
		});
	},

	show_air_ticket_entitlement(frm) {
		frappe.call({
			method: "hrms_qatar.hrms_qatar.utils.air_ticket.get_entitlement_for_form",
			args: { employee: frm.doc.employee, on_date: frm.doc.from_date || frm.doc.posting_date },
			callback({ message: e }) {
				if (!e || e.status === "No Rule") return;
				const fmt = (d) => (d ? frappe.datetime.str_to_user(d) : "-");
				const text =
					e.status === "Not Eligible"
						? __("Air ticket: not eligible")
						: e.status === "Due"
							? __("Air ticket: entitled (due since {0}, {1})", [fmt(e.entitled_from), e.rule])
							: __("Air ticket: not yet due, entitled from {0} ({1})", [fmt(e.entitled_from), e.rule]);
				frm.dashboard.set_headline_alert(
					`<div class="small">${text}</div>`,
					e.status === "Due" ? "green" : "orange"
				);
			},
		});
	},

	render_leave_balance(frm) {
		const data = frm.leave_details;
		if (!data || jQuery.isEmptyObject(data)) {
			frm.set_df_property("leave_balance_html", "options", `<p class="text-muted">${__("No leaves allocated.")}</p>`);
			return;
		}

		let html = `<table class="table table-bordered small"><thead><tr>
			<th style="width:20%">${__("Leave Type")}</th>
			<th style="width:16%" class="text-right">${__("Total")}</th>
			<th style="width:16%" class="text-right">${__("Expired")}</th>
			<th style="width:16%" class="text-right">${__("Used")}</th>
			<th style="width:16%" class="text-right">${__("Pending")}</th>
			<th style="width:16%" class="text-right">${__("Available")}</th>
		</tr></thead><tbody>`;

		for (const [key, val] of Object.entries(data)) {
			const color = cint(val.remaining_leaves) > 0 ? "green" : "red";
			html += `<tr>
				<td>${key}</td>
				<td class="text-right">${val.total_leaves}</td>
				<td class="text-right">${val.expired_leaves}</td>
				<td class="text-right">${val.leaves_taken}</td>
				<td class="text-right">${val.leaves_pending_approval}</td>
				<td class="text-right" style="color:${color}">${val.remaining_leaves}</td>
			</tr>`;
		}
		html += "</tbody></table>";
		frm.set_df_property("leave_balance_html", "options", html);
	},

	async set_employee(frm) {
		if (frm.doc.employee) return;
		const employee = await hrms.get_current_employee(frm);
		if (employee) frm.set_value("employee", employee);
	},

	employee(frm) {
		frm.trigger("make_dashboard");
		frm.trigger("set_leave_approver");
		frm.trigger("fetch_document_expiry_status");
		frm.trigger("fetch_last_rejoining_date");
	},

	fetch_last_rejoining_date(frm) {
		if (!frm.doc.employee) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining.get_last_rejoining_date",
			args: { employee: frm.doc.employee },
			callback(r) {
				frm.set_value("last_rejoining_date", r?.message || null);
			},
		});
	},

	leave_approver(frm) {
		if (frm.doc.leave_approver) {
			frm.set_value("leave_approver_name", frappe.user.full_name(frm.doc.leave_approver));
		}
	},

	from_date(frm) {
		frm.trigger("validate_dates");
		frm.trigger("make_dashboard");
		frm.trigger("calculate_total_days");
		frm.trigger("auto_fill_first_row_from_date");
	},

	auto_fill_first_row_from_date(frm) {
		if (!frm.doc.from_date) return;
		const items = frm.doc.leave_details || [];
		if (items.length > 0 && !items[0].from_date) {
			frappe.model.set_value(items[0].doctype, items[0].name, "from_date", frm.doc.from_date);
		}
	},

	to_date(frm) {
		frm.trigger("validate_dates");
		frm.trigger("make_dashboard");
		frm.trigger("calculate_total_days");
		frm.trigger("fetch_document_expiry_status");
		frm.trigger("set_expected_rejoining_date");
	},

	set_expected_rejoining_date(frm) {
		frm.set_value("expected_rejoining_date", frm.doc.to_date ? frappe.datetime.add_days(frm.doc.to_date, 1) : null);
	},

	fetch_document_expiry_status(frm) {
		if (!frm.doc.employee || !frm.doc.to_date) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.vacation_request.vacation_request.get_document_expiry_status",
			args: { employee: frm.doc.employee, to_date: frm.doc.to_date },
			callback(r) {
				if (!r?.message) return;
				frm.clear_table("document_status");
				r.message.forEach((doc) => {
					let row = frm.add_child("document_status");
					Object.assign(row, doc);
				});
				frm.refresh_field("document_status");
				frm.trigger("show_document_expiry_warning");
			},
		});
	},

	show_document_expiry_warning(frm) {
		const docs = frm.doc.document_status || [];
		const expiring = docs.filter((d) => d.status === "Expiring Soon");
		const expired = docs.filter((d) => d.status === "Expired");

		if (!expired.length && !expiring.length) {
			frm.dashboard.clear_headline();
			return;
		}

		let msg = "";
		if (expired.length) msg += `<strong style="color:red">${__("Expired:")}</strong> ${expired.map((d) => d.document_name).join(", ")}<br>`;
		if (expiring.length) msg += `<strong style="color:orange">${__("Expiring Soon:")}</strong> ${expiring.map((d) => d.document_name).join(", ")}`;
		frm.dashboard.set_headline_alert(msg);
	},

	validate_dates(frm) {
		if (frm.doc.from_date && frm.doc.to_date && frm.doc.to_date < frm.doc.from_date) {
			frappe.msgprint(__("To Date cannot be before From Date"));
			frm.set_value("to_date", frm.doc.from_date);
		}
	},

	calculate_total_days(frm) {
		let total = 0;
		(frm.doc.leave_details || []).forEach((row) => (total += flt(row.days)));
		frm.set_value("total_days", total);
	},

	set_leave_approver(frm) {
		if (!frm.doc.employee) return;
		frappe.call({
			method: "hrms.hr.doctype.leave_application.leave_application.get_leave_approver",
			args: { employee: frm.doc.employee },
			callback(r) {
				if (r?.message) frm.set_value("leave_approver", r.message);
			},
		});
	},
});

frappe.ui.form.on("Vacation Leave Detail", {
	leave_details_add(frm, cdt, cdn) {
		const items = frm.doc.leave_details || [];
		if (items.length === 1 && frm.doc.from_date) {
			frappe.model.set_value(cdt, cdn, "from_date", frm.doc.from_date);
		} else if (items.length > 1) {
			const prev = items[items.length - 2];
			if (prev?.to_date) {
				frappe.model.set_value(cdt, cdn, "from_date", frappe.datetime.add_days(prev.to_date, 1));
			}
		}
	},

	leave_type(frm, cdt, cdn) {
		calculate_row_days(frm, cdt, cdn);
	},

	from_date(frm, cdt, cdn) {
		validate_row_dates(frm, cdt, cdn);
		calculate_row_days(frm, cdt, cdn);
	},

	to_date(frm, cdt, cdn) {
		validate_row_dates(frm, cdt, cdn);
		calculate_row_days(frm, cdt, cdn);
		auto_fill_next_row(frm, cdt, cdn);
	},

	leave_details_remove(frm) {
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
	if (!row.leave_type || !row.from_date || !row.to_date || !frm.doc.employee) return;

	frappe.call({
		method: "hrms_qatar.hrms_qatar.doctype.vacation_request.vacation_request.calculate_leave_days",
		args: { employee: frm.doc.employee, leave_type: row.leave_type, from_date: row.from_date, to_date: row.to_date },
		callback(r) {
			if (r?.message) {
				frappe.model.set_value(cdt, cdn, "days", r.message.days);
				frappe.model.set_value(cdt, cdn, "leave_balance", r.message.balance);
				frm.trigger("calculate_total_days");
			}
		},
	});
}

function auto_fill_next_row(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const items = frm.doc.leave_details || [];
	const idx = items.findIndex((item) => item.name === row.name);

	if (idx >= 0 && idx < items.length - 1 && row.to_date) {
		const next = items[idx + 1];
		if (next && !next.from_date) {
			frappe.model.set_value(next.doctype, next.name, "from_date", frappe.datetime.add_days(row.to_date, 1));
		}
	}
}
