app_name = "hrms_qatar"
app_title = "Hrms Qatar"
app_publisher = "Badeel Technology"
app_description = "This app consist of hrms customization of Qatar"
app_email = "aadhil@badeeltechnology.com"
app_license = "mit"

# Fixtures
# ---------
fixtures = [
	{
		"doctype": "Custom Field",
		"filters": [["module", "=", "Hrms Qatar"]]
	}
]

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "hrms_qatar",
# 		"logo": "/assets/hrms_qatar/logo.png",
# 		"title": "Hrms Qatar",
# 		"route": "/hrms_qatar",
# 		"has_permission": "hrms_qatar.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/hrms_qatar/css/hrms_qatar.css"
app_include_js = "/assets/hrms_qatar/js/approval_ui.js"

# include js, css files in header of web template
# web_include_css = "/assets/hrms_qatar/css/hrms_qatar.css"
# web_include_js = "/assets/hrms_qatar/js/hrms_qatar.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "hrms_qatar/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Full and Final Statement": "public/js/full_and_final_statement.js",
	"Payroll Entry": "public/js/payroll_entry.js",
	"Employee": "public/js/employee.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "hrms_qatar/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "hrms_qatar.utils.jinja_methods",
# 	"filters": "hrms_qatar.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "hrms_qatar.install.before_install"
# after_install = "hrms_qatar.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "hrms_qatar.uninstall.before_uninstall"
# after_uninstall = "hrms_qatar.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "hrms_qatar.utils.before_app_install"
# after_app_install = "hrms_qatar.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "hrms_qatar.utils.before_app_uninstall"
# after_app_uninstall = "hrms_qatar.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "hrms_qatar.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

permission_query_conditions = {
	"Workflow Action": "hrms_qatar.hrms_qatar.approval_utils.workflow_action_permission_query",
}

has_permission = {
	"Workflow Action": "hrms_qatar.hrms_qatar.approval_utils.workflow_action_has_permission",
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Salary Slip": {
		"before_validate": "hrms_qatar.hrms_qatar.overrides.salary_slip.calculate_annual_leave_days",
		"on_submit": "hrms_qatar.hrms_qatar.overrides.salary_slip.update_vacation_salary_status",
		"on_cancel": "hrms_qatar.hrms_qatar.overrides.salary_slip.update_vacation_salary_status",
	},
	"Journal Entry": {
		"on_submit": "hrms_qatar.hrms_qatar.overrides.journal_entry.update_vacation_salary_paid_amount",
		"on_cancel": "hrms_qatar.hrms_qatar.overrides.journal_entry.update_vacation_salary_paid_amount",
	},
	# Custom Approval — block direct submit for these doctypes
	"Vacation Request": {
		"before_submit": "hrms_qatar.hrms_qatar.approval_utils.validate_approval_before_submit",
	},
	"Letter": {
		"before_submit": "hrms_qatar.hrms_qatar.approval_utils.validate_approval_before_submit",
	},
	# Add more doctypes here when enabling approval for them, e.g.:
	# "Employee Rejoining": {
	# 	"before_submit": "hrms_qatar.hrms_qatar.approval_utils.validate_approval_before_submit",
	# },
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"hrms_qatar.tasks.all"
# 	],
# 	"daily": [
# 		"hrms_qatar.tasks.daily"
# 	],
# 	"hourly": [
# 		"hrms_qatar.tasks.hourly"
# 	],
# 	"weekly": [
# 		"hrms_qatar.tasks.weekly"
# 	],
# 	"monthly": [
# 		"hrms_qatar.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "hrms_qatar.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
extend_doctype_class = {
	"Payroll Entry": "hrms_qatar.hrms_qatar.overrides.payroll_entry.PayrollEntryQatarMixin",
	"Overtime Slip": "hrms_qatar.hrms_qatar.overrides.overtime_slip.OvertimeSlipQatarMixin",
	"Full and Final Statement": "hrms_qatar.hrms_qatar.overrides.full_and_final_statement.FullAndFinalStatementQatarMixin",
	"Gratuity": "hrms_qatar.hrms_qatar.overrides.gratuity.GratuityQatarMixin",
	"Salary Structure Assignment": "hrms_qatar.hrms_qatar.overrides.salary_structure_assignment.SalaryStructureAssignmentQatarMixin",
}

# Overriding Methods
# ------------------------------

override_whitelisted_methods = {
	"hrms.hr.doctype.full_and_final_statement.full_and_final_statement.get_account_and_amount": "hrms_qatar.hrms_qatar.overrides.full_and_final_statement.get_account_and_amount",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "hrms_qatar.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["hrms_qatar.utils.before_request"]
# after_request = ["hrms_qatar.utils.after_request"]

# Job Events
# ----------
# before_job = ["hrms_qatar.utils.before_job"]
# after_job = ["hrms_qatar.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"hrms_qatar.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

