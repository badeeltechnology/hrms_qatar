// Shared approval UI functions
// Called from each doctype's refresh handler via: ApprovalUI.on_refresh(frm)

window.ApprovalUI = {
	_enabled: null,

	check_enabled() {
		if (this._enabled !== null) return this._enabled;
		frappe.call({
			method: "hrms_qatar.hrms_qatar.approval_utils.check_custom_approval_enabled",
			async: false,
			callback: (r) => { this._enabled = r?.message ? true : false; },
		});
		return this._enabled;
	},

	on_refresh(frm) {
		// Remove previous approval sections from dashboard
		frm.dashboard.parent.find(".custom").remove();

		if (!this.check_enabled()) return;

		// Fetch approval data synchronously
		let data = null;
		frappe.call({
			method: "hrms_qatar.hrms_qatar.approval_utils.get_approval_data",
			args: { reference_doctype: frm.doctype, reference_name: frm.doc.name },
			async: false,
			callback(r) { data = r?.message || null; },
		});

		if (data) this.render(frm, data);
		this.setup_buttons(frm, data);
	},

	render(frm, data) {
		const approvals = data.approvals || [];
		if (!approvals.length) return;

		const C = {
			Approved: { bg: "var(--green-100)", bd: "var(--green-500)", tx: "var(--green-700)", ic: "\u2713" },
			Skipped:  { bg: "var(--green-100)", bd: "var(--green-500)", tx: "var(--green-700)", ic: "\u00bb" },
			Rejected: { bg: "var(--red-100)",   bd: "var(--red-500)",   tx: "var(--red-700)",   ic: "\u2717" },
			Active:   { bg: "var(--blue-100)",  bd: "var(--blue-500)",  tx: "var(--blue-700)",  ic: "\u25cf" },
			Pending:  { bg: "var(--gray-100)",  bd: "var(--gray-300)",  tx: "var(--text-muted)", ic: "" },
		};

		let h = '<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:4px 0;">';
		approvals.forEach((row, i) => {
			const active = row.status === "Pending" && row.level === data.current_level;
			const st = active ? "Active" : (row.status === "Skipped" ? "Skipped" : row.status);
			const c = C[st] || C.Pending;
			const dt = row.action_date ? frappe.datetime.str_to_user(row.action_date) : "";
			const tip = [row.approver_name, __(st), dt, row.remarks].filter(Boolean).join(" \u2014 ");

			h += `<div style="text-align:center;min-width:80px;" title="${frappe.utils.escape_html(tip)}">
				<div style="width:32px;height:32px;border-radius:50%;border:2px solid ${c.bd};background:${c.bg};color:${c.tx};display:inline-flex;align-items:center;justify-content:center;font-size:var(--text-sm);font-weight:600;">${c.ic || row.level}</div>
				<div style="font-size:var(--text-xs);font-weight:600;margin-top:4px;color:${c.tx};">${frappe.utils.escape_html(row.role_label)}</div>
				<div style="font-size:var(--text-xs);color:var(--text-muted);">${frappe.utils.escape_html(row.approver_name || "")}</div>
				${dt ? `<div style="font-size:var(--text-xs);color:var(--text-light);">${dt}</div>` : ""}
			</div>`;
			if (i < approvals.length - 1) {
				const done = row.status === "Approved" || row.status === "Skipped";
				h += `<div style="flex:1;height:1px;background:${done ? "var(--green-300)" : "var(--border-color)"};min-width:16px;max-width:48px;"></div>`;
			}
		});
		h += "</div>";

		if (data.status === "Pending" && data.current_approver_name)
			h += `<div style="font-size:var(--text-sm);color:var(--text-muted);margin-top:4px;">${__("Pending with")}: <strong>${frappe.utils.escape_html(data.current_approver_name)}</strong></div>`;
		else if (data.status === "Approved")
			h += `<div style="font-size:var(--text-sm);margin-top:4px;"><span class="indicator green">${__("All levels approved")}</span></div>`;
		else if (data.status === "Rejected") {
			const rr = approvals.find(r => r.status === "Rejected");
			if (rr) h += `<div style="font-size:var(--text-sm);margin-top:4px;"><span class="indicator red">${__("Rejected by {0}", [frappe.utils.escape_html(rr.approver_name)])}${rr.remarks ? ": " + frappe.utils.escape_html(rr.remarks) : ""}</span></div>`;
		}

		// Use Frappe's dashboard.add_section — it gets auto-cleaned by Frappe on refresh
		frm.dashboard.add_section(h, __("Approval"));
		frm.dashboard.show();
	},

	setup_buttons(frm, data) {
		frm.page.remove_inner_button(__("Submit for Approval"));
		frm.page.remove_inner_button(__("Resend for Approval"));
		frm.page.remove_inner_button(__("Approve"));
		frm.page.remove_inner_button(__("Reject"));
		frm.page.remove_inner_button(__("HR Override Reject"), __("Actions"));
		if (frm.doc.docstatus !== 0) return;

		if (!data) {
			if (!frm.doc.employee) return;
			frm.add_custom_button(__("Submit for Approval"), () => {
				frappe.call({ method: "hrms_qatar.hrms_qatar.approval_utils.submit_for_approval",
					args: { reference_doctype: frm.doctype, reference_name: frm.doc.name },
					freeze: true, freeze_message: __("Submitting..."),
					callback(r) { if (r?.message) frm.reload_doc(); } });
			}, null).addClass("btn-primary");
			return;
		}
		if (data && data.status === "Rejected") {
			frm.add_custom_button(__("Resend for Approval"), () => {
				frappe.confirm(
					__("This will reset all approvals and restart from Level 1. Continue?"),
					() => {
						frappe.call({
							method: "hrms_qatar.hrms_qatar.approval_utils.resend_for_approval",
							args: { reference_doctype: frm.doctype, reference_name: frm.doc.name },
							freeze: true, freeze_message: __("Resending..."),
							callback(r) { if (r?.message) frm.reload_doc(); },
						});
					}
				);
			}, null).addClass("btn-primary");
			return;
		}
		if (data.status !== "Pending") return;

		if (data.current_approver === frappe.session.user) {
			frm.dashboard.set_headline_alert(`<strong>${__("This document requires your approval")}</strong>`);
			frm.add_custom_button(__("Approve"), () => {
				frappe.prompt({ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks (optional)") }, (v) => {
					frappe.call({ method: "hrms_qatar.hrms_qatar.approval_utils.process_approval_action",
						args: { reference_doctype: frm.doctype, reference_name: frm.doc.name, action: "approve", remarks: v.remarks },
						freeze: true, callback(r) { if (r?.message) frm.reload_doc(); } });
				}, __("Approve"), __("Approve"));
			}, null).addClass("btn-primary");
			frm.add_custom_button(__("Reject"), () => {
				frappe.prompt({ fieldname: "remarks", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }, (v) => {
					frappe.call({ method: "hrms_qatar.hrms_qatar.approval_utils.process_approval_action",
						args: { reference_doctype: frm.doctype, reference_name: frm.doc.name, action: "reject", remarks: v.remarks },
						freeze: true, callback(r) { if (r?.message) frm.reload_doc(); } });
				}, __("Reject"), __("Reject"));
			}, null).addClass("btn-danger");
		}
		if (frappe.user_roles.includes("HR Manager")) {
			frm.add_custom_button(__("HR Override Reject"), () => {
				frappe.prompt({ fieldname: "remarks", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }, (v) => {
					frappe.call({ method: "hrms_qatar.hrms_qatar.approval_utils.hr_override_reject_action",
						args: { reference_doctype: frm.doctype, reference_name: frm.doc.name, remarks: v.remarks },
						freeze: true, callback(r) { if (r?.message) frm.reload_doc(); } });
				}, __("HR Override Reject"), __("Reject"));
			}, __("Actions"));
		}
	},
};
