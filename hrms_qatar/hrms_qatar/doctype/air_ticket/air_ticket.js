// Copyright (c) 2026, Badeel Technology and contributors
// For license information, please see license.txt

frappe.ui.form.on("Air Ticket", {
	setup(frm) {
		frm.set_query("employee", erpnext.queries.employee);
		frm.set_query("vacation_request", () => ({
			filters: { employee: frm.doc.employee, docstatus: 1 },
		}));
		frm.set_query("booked_through", () => ({ filters: { disabled: 0 } }));
	},

	refresh(frm) {
		frm.trigger("show_entitlement");
	},

	employee(frm) {
		if (!frm.doc.employee) return;
		frappe.db.get_value("Employee", frm.doc.employee, "home_airport").then(({ message }) => {
			if (message?.home_airport && !frm.doc.to_airport) {
				frm.set_value("to_airport", message.home_airport);
			}
		});
		frm.trigger("show_entitlement");
	},

	departure_date(frm) {
		frm.trigger("show_entitlement");
	},

	show_entitlement(frm) {
		frm.dashboard.clear_headline();
		if (!frm.doc.employee) return;
		frappe.call({
			method: "hrms_qatar.hrms_qatar.utils.air_ticket.get_entitlement_for_form",
			args: {
				employee: frm.doc.employee,
				on_date: frm.doc.departure_date || frappe.datetime.get_today(),
				exclude: frm.is_new() ? null : frm.doc.name,
			},
			callback({ message: e }) {
				if (!e) return;
				frm.dashboard.set_headline(air_ticket_entitlement_text(e), air_ticket_entitlement_color(e));
			},
		});
	},
});

function air_ticket_entitlement_color(e) {
	return { Due: "green", "Not Due": "orange", "Not Eligible": "red", "No Rule": "red" }[e.status] || "blue";
}

function air_ticket_entitlement_text(e) {
	const fmt = (d) => (d ? frappe.datetime.str_to_user(d) : "-");
	if (e.status === "Not Eligible") return __("Not eligible for air tickets (see the Employee record).");
	if (e.status === "No Rule")
		return __("No Air Ticket Rule matches this employee. Add one in HRMS Qatar Settings.");
	const since = __("{0} since {1}", [__(e.cycle_start_source), fmt(e.cycle_start)]);
	const rule = __("{0}: one ticket every {1} months", [e.rule, e.months]);
	const due =
		e.status === "Due"
			? __("Entitled since {0}", [fmt(e.entitled_from)])
			: __("Entitled from {0} ({1} days to go)", [fmt(e.entitled_from), e.days_to_due]);
	return `${due}. ${rule}. ${since}.`;
}
