frappe.ui.form.on("Employee", {
	refresh(frm) {
		if (!frm.doc.approval_flow) return;

		if (frm._custom_approval_checked !== undefined) {
			if (frm._custom_approval_checked) frm.trigger("render_approval_flow_preview");
			return;
		}

		frappe.call({
			method: "hrms_qatar.hrms_qatar.approval_utils.check_custom_approval_enabled",
			async: false,
			callback(r) {
				frm._custom_approval_checked = r?.message ? true : false;
				if (frm._custom_approval_checked) frm.trigger("render_approval_flow_preview");
			},
		});
	},

	approval_flow(frm) {
		if (frm._custom_approval_checked) {
			frm.trigger("render_approval_flow_preview");
		}
	},

	render_approval_flow_preview(frm) {
		if (!frm.doc.approval_flow) {
			frm.set_df_property("approval_flow_preview", "options", "");
			return;
		}

		frappe.call({
			method: "hrms_qatar.hrms_qatar.approval_utils.get_approval_flow_preview",
			args: { employee: frm.doc.name },
			callback(r) {
				if (!r?.message) {
					frm.set_df_property("approval_flow_preview", "options",
						`<p class="text-muted">${__("No active approval flow found")}</p>`);
					return;
				}

				const flow = r.message;
				let html = `<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:8px 0;">`;

				flow.levels.forEach((level, i) => {
					html += `<div style="text-align:center;min-width:80px;">
						<div style="width:32px;height:32px;border-radius:50%;background:var(--bg-gray);color:var(--text-muted);display:inline-flex;align-items:center;justify-content:center;font-size:var(--text-sm);font-weight:600;">${level.level}</div>
						<div style="font-size:var(--text-xs);font-weight:600;margin-top:4px;color:var(--text-color);">${frappe.utils.escape_html(level.role_label)}</div>
						<div style="font-size:var(--text-xs);color:var(--text-muted);">${frappe.utils.escape_html(level.approver_name || level.approver)}</div>
					</div>`;

					if (i < flow.levels.length - 1) {
						html += `<div style="flex:1;height:1px;background:var(--border-color);min-width:16px;max-width:48px;"></div>`;
					}
				});

				html += `</div>`;
				frm.set_df_property("approval_flow_preview", "options", html);
			},
		});
	},
});
