import frappe


def execute():
	"""Demerger rows were kept in Script Corporate Action Scrip; they now have their own table."""
	rows = frappe.db.sql(
		"""
		select r.* from `tabScript Corporate Action Scrip` r
		join `tabScript Corporate Action` a on a.name = r.parent
		where a.action_type = 'Demerger' and r.parentfield = 'scrip_rows'
		""",
		as_dict=True,
	)
	for r in rows:
		frappe.get_doc(
			{
				"doctype": "Script Corporate Action Demerger",
				"parent": r.parent,
				"parenttype": "Script Corporate Action",
				"parentfield": "demerger_rows",
				"idx": r.idx,
				"script": r.script,
				"share_ratio": r.share_ratio or f"{r.new_shares:g}:{r.old_shares:g}",
				"new_shares": r.new_shares,
				"old_shares": r.old_shares,
				"cost_percent": r.cost_percent,
				"entitlement": r.entitlement,
				"new_qty": r.new_qty,
				"dropped_fraction": r.dropped_fraction,
				"new_cost": r.new_cost,
				"new_rate": (r.new_cost / r.new_qty) if r.new_qty else 0,
			}
		).db_insert()
		frappe.db.delete("Script Corporate Action Scrip", r.name)
