frappe.listview_settings["Vacation Request"] = {
	add_fields: ["custom_approval_status", "custom_current_approver"],

	formatters: {
		custom_approval_status(value, df, doc) {
			if (!value || !window.ApprovalUI || !ApprovalUI.check_enabled()) return value || "";

			const colors = {
				"Pending Approval": "orange",
				"Approved": "green",
				"Rejected": "red",
			};
			const color = colors[value] || "gray";
			const label = value === "Pending Approval" && doc.custom_current_approver
				? __("Pending: {0}", [doc.custom_current_approver])
				: __(value);

			return `<span class="indicator-pill ${color}" style="cursor:pointer"
				onclick="event.stopPropagation(); ApprovalUI.show_dialog('${doc.doctype}', '${doc.name}')">
				${label}
			</span>`;
		},
	},
};
