import frappe


def execute():
	frappe.db.sql("""
		UPDATE `tabEmployee Rejoining` er
		INNER JOIN `tabVacation Request` vr ON vr.name = er.vacation_request
		SET er.leave_approver = vr.leave_approver,
			er.leave_approver_name = vr.leave_approver_name
		WHERE er.vacation_request IS NOT NULL
			AND (er.leave_approver IS NULL OR er.leave_approver = '')
	""")
