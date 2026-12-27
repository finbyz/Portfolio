from frappe.desk.reportview import build_match_conditions


def get_portfolio_permission_condition():
	"""SQL condition that keeps only the Investment Portfolio records (alias `p`) the user may read.

	The reports use plain SQL. Frappe filters their rows afterwards, but not the summary and chart,
	so the limit has to be in the query. Empty when the user has no restriction.
	"""
	match_conditions = build_match_conditions("Investment Portfolio")
	if not match_conditions:
		return ""

	return f"p.name IN (SELECT `tabInvestment Portfolio`.name FROM `tabInvestment Portfolio` WHERE {match_conditions})"
