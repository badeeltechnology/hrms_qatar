frappe.ui.form.on("Leave Encashment", {
	encashment_days: function(frm) {
		if (frm.doc.custom_encashment_rate_per_day) {
			frm.set_value(
				"encashment_amount",
				flt(frm.doc.encashment_days) * flt(frm.doc.custom_encashment_rate_per_day)
			);
		}
	}
});
