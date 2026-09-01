frappe.ui.form.on("Letter", {
	setup(frm) {
		frm.set_query("employee", erpnext.queries.employee);
	},

	refresh(frm) {
		if (frm.doc.employee) {
			frm.trigger("show_data_preview");
		}

		// Custom approval UI
		if (window.ApprovalUI) {
			ApprovalUI.on_refresh(frm);
		}
	},

	employee(frm) {
		if (!frm.doc.employee) {
			frm.set_df_property("data_preview_html", "options", "");
			return;
		}

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.letter.letter.get_employee_letter_data",
			args: { employee: frm.doc.employee },
			callback(r) {
				if (!r.message) return;
				const d = r.message;
				frm.set_value("employee_name", d.employee_name || "");
				frm.set_value("designation", d.designation || "");
				frm.set_value("department", d.department || "");
				frm.set_value("company", d.company || "");
				frm.trigger("show_data_preview");
			},
		});
	},

	letter_template(frm) {
		if (!frm.doc.letter_template || frm.is_new()) return;

		frm.save().then(() => {
			frappe.call({
				method: "hrms_qatar.hrms_qatar.doctype.letter.letter.render_letter_template",
				args: { template_name: frm.doc.letter_template, doc_name: frm.doc.name },
				callback(r) {
					if (r?.message) {
						if (r.message.subject) frm.set_value("subject", r.message.subject);
						if (r.message.content) frm.set_value("content", r.message.content);
					}
				},
			});
		});
	},

	show_data_preview(frm) {
		if (!frm.doc.employee) return;

		frappe.call({
			method: "hrms_qatar.hrms_qatar.doctype.letter.letter.get_available_variables",
			args: { employee: frm.doc.employee },
			callback(r) {
				if (!r?.message) return;
				const vars = r.message;

				let html = `<p class="text-muted small">${__("These variables are available in Letter Templates. Use")} <code>{{ variable_name }}</code> ${__("syntax.")}</p>`;
				html += `<table class="table table-bordered small">
					<thead><tr>
						<th>${__("Variable")}</th>
						<th>${__("Label")}</th>
						<th>${__("Current Value")}</th>
						<th>${__("Source")}</th>
					</tr></thead><tbody>`;

				// Show salary first, then employee fields
				const salary_vars = {};
				const emp_vars = {};
				Object.keys(vars).forEach(key => {
					if (vars[key].source === "Salary") salary_vars[key] = vars[key];
					else emp_vars[key] = vars[key];
				});

				// Salary section
				Object.keys(salary_vars).forEach(key => {
					const v = salary_vars[key];
					html += `<tr>
						<td><code>{{ ${key} }}</code></td>
						<td>${v.label}</td>
						<td><strong>${frappe.utils.escape_html(v.value)}</strong></td>
						<td><span class="indicator-pill green no-indicator-dot">${v.source}</span></td>
					</tr>`;
				});

				// Key employee fields
				const key_fields = ["employee_name", "designation", "department", "company",
					"date_of_joining", "custom_qid_number", "passport_number", "gender"];
				key_fields.forEach(key => {
					if (emp_vars[key]) {
						const v = emp_vars[key];
						html += `<tr>
							<td><code>{{ ${key} }}</code></td>
							<td>${v.label}</td>
							<td>${frappe.utils.escape_html(v.value)}</td>
							<td><span class="indicator-pill blue no-indicator-dot">${v.source}</span></td>
						</tr>`;
						delete emp_vars[key];
					}
				});

				html += `</tbody></table>`;
				html += `<details class="small"><summary class="text-muted">${__("Show all {0} employee fields", [Object.keys(emp_vars).length])}</summary>`;
				html += `<table class="table table-bordered small mt-2"><tbody>`;
				Object.keys(emp_vars).sort().forEach(key => {
					const v = emp_vars[key];
					html += `<tr>
						<td><code>{{ ${key} }}</code></td>
						<td>${v.label}</td>
						<td>${frappe.utils.escape_html(v.value)}</td>
					</tr>`;
				});
				html += `</tbody></table></details>`;

				frm.set_df_property("data_preview_html", "options", html);
			},
		});
	},
});
