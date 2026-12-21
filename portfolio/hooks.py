from . import __version__ as app_version

app_name = "portfolio"
app_title = "Portfolio"
app_publisher = "FinByz Tech Pvt. Ltd."
app_description = "Track shares, mutual funds and ETFs your company holds, with automatic journals, bonus, split and holding reports"
app_email = "info@finbyz.tech"
app_license = "gpl-3.0"

required_apps = ["erpnext"]

# Includes in <head>
# ------------------

fixtures = [{
    "doctype": "Custom Field",
        "filters": {
            "module": ["in", ["Portfolio"]]
            }
    }
]


# include js, css files in header of desk.html
# app_include_css = "/assets/portfolio/css/portfolio.css"
# app_include_js = "/assets/portfolio/js/portfolio.js"

# include js, css files in header of web template
# web_include_css = "/assets/portfolio/css/portfolio.css"
# web_include_js = "/assets/portfolio/js/portfolio.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "portfolio/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Journal Entry" : "public/js/journal_entry.js",
	"Company" : "public/js/company.js"
	}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
#	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
#	"methods": "portfolio.utils.jinja_methods",
#	"filters": "portfolio.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "portfolio.create_segment_for_portfolio.before_install"
after_install = "portfolio.create_doc.create_document.after_install"

# Uninstallation
# ------------

# before_uninstall = "portfolio.uninstall.before_uninstall"
# after_uninstall = "portfolio.uninstall.after_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "portfolio.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
#	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
#	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
#	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Journal Entry": {		
		"before_cancel": "portfolio.portfolio.doctype.journal_entry.on_cancel"
	}
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
#	"all": [
#		"portfolio.tasks.all"
#	],
#	"daily": [
#		"portfolio.tasks.daily"
#	],
#	"hourly": [
#		"portfolio.tasks.hourly"
#	],
#	"weekly": [
#		"portfolio.tasks.weekly"
#	],
#	"monthly": [
#		"portfolio.tasks.monthly"
#	],
# }

# Testing
# -------

# before_tests = "portfolio.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
#	"frappe.desk.doctype.event.event.get_events": "portfolio.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
#	"Task": "portfolio.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["portfolio.utils.before_request"]
# after_request = ["portfolio.utils.after_request"]

# Job Events
# ----------
# before_job = ["portfolio.utils.before_job"]
# after_job = ["portfolio.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
#	{
#		"doctype": "{doctype_1}",
#		"filter_by": "{filter_by}",
#		"redact_fields": ["{field_1}", "{field_2}"],
#		"partial": 1,
#	},
#	{
#		"doctype": "{doctype_2}",
#		"filter_by": "{filter_by}",
#		"partial": 1,
#	},
#	{
#		"doctype": "{doctype_3}",
#		"strict": False,
#	},
#	{
#		"doctype": "{doctype_4}"
#	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
#	"portfolio.auth.validate"
# ]


# Apps screen tile (added Dec 2026, FinByz logo set)
add_to_apps_screen = [
	{
		"name": "portfolio",
		"logo": "/assets/portfolio/images/portfolio-logo.svg",
		"title": "Investment Portfolio",
		"route": "/app/portfolio-management",
	}
]
