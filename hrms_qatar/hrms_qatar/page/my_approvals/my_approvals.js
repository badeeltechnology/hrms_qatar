frappe.pages["my-approvals"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("My Approvals"),
		single_column: true,
	});

	page.main.addClass("frappe-card");
	page.$content = $('<div style="padding: 15px;"></div>').appendTo(page.main);
	page.set_primary_action(__("Refresh"), () => load_approvals(page), "refresh");
	load_approvals(page);
};

frappe.pages["my-approvals"].on_page_show = function (wrapper) {
	load_approvals(wrapper.page);
};

function load_approvals(page) {
	page.$content.html(`<div class="text-muted text-center" style="padding:40px;">${__("Loading...")}</div>`);

	frappe.call({
		method: "hrms_qatar.hrms_qatar.page.my_approvals.my_approvals.get_approvals",
		callback(r) {
			render_approvals(page, r?.message || []);
		},
	});
}

function render_approvals(page, data) {
	if (!data.length) {
		page.$content.html(
			`<div class="text-muted text-center" style="padding:60px;">
				<div style="font-size:48px;margin-bottom:15px;">&#10003;</div>
				<h4>${__("All caught up!")}</h4>
				<p>${__("No pending approvals")}</p>
			</div>`
		);
		return;
	}

	let html = `<div class="mb-3 text-muted small">${__("{0} pending approval(s)", [data.length])}</div>`;
	html += `<div class="list-group">`;

	data.forEach((d) => {
		const dt_label = __(d.reference_doctype);
		const date = frappe.datetime.prettyDate(d.creation);
		const link = `/app/${frappe.router.slug(d.reference_doctype)}/${d.reference_name}`;

		html += `<a href="${link}" class="list-group-item list-group-item-action" style="padding:12px 15px;">
			<div class="d-flex justify-content-between align-items-start">
				<div>
					<div style="font-weight:600;">${frappe.utils.escape_html(d.employee_name)}</div>
					<div class="text-muted small">
						${frappe.utils.escape_html(dt_label)} &middot; ${frappe.utils.escape_html(d.reference_name)}
						&middot; ${frappe.utils.escape_html(d.company || "")}
					</div>
				</div>
				<div class="text-right">
					<span class="indicator-pill orange">${frappe.utils.escape_html(d.current_role_label || "Level " + d.current_level)}</span>
					<div class="text-muted small mt-1">${date}</div>
				</div>
			</div>
		</a>`;
	});

	html += `</div>`;
	page.$content.html(html);
}
