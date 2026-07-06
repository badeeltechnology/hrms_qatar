const existing_settings = frappe.listview_settings["Payroll Entry"] || {};

frappe.listview_settings["Payroll Entry"] = Object.assign({}, existing_settings, {
	onload: function (listview) {
		if (existing_settings.onload) existing_settings.onload(listview);

		const original_render = listview.render.bind(listview);
		listview.render = function () {
			original_render();
			update_payment_indicators(listview);
		};
	},

	button: {
		show: function (doc) {
			return doc.docstatus === 1;
		},
		get_label: function () {
			return __("...");
		},
		get_description: function () {
			return "";
		},
		action: function () {},
	},
});

function update_payment_indicators(listview) {
	const submitted = listview.data.filter((d) => d.docstatus === 1);
	if (!submitted.length) return;

	const names = submitted.map((d) => d.name);

	frappe.call({
		method: "hrms_qatar.hrms_qatar.overrides.payroll_entry.get_payment_status",
		args: { payroll_entries: names },
		async: true,
		callback: function (r) {
			if (!r.message) return;
			const paid_set = new Set(r.message);

			listview.$result.find(".btn-action").each(function () {
				const $btn = $(this);
				const name = $btn.data("name");
				if (!name) return;

				$btn.off("click");

				if (paid_set.has(name)) {
					$btn.removeClass("btn-default btn-warning")
						.addClass("btn-success")
						.html(__("Paid"));
				} else {
					$btn.removeClass("btn-default btn-success")
						.addClass("btn-warning")
						.html(__("Unpaid"));
				}
			});
		},
	});
}
