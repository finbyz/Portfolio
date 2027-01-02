# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Script Holdings (new flow). Balance qty, moving rate and holding value per script and
company as on a date, with realised P&L for a period (FR-08).

The summary compares the holding value with the GL balance of the Capital Accounts used
by Script Entry. Until old Investment Portfolio data is moved to the new doctypes, the
GL balance also contains the old holdings, so a difference is expected.
The old Script-Wise Portfolio Holdings Report is unchanged.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from portfolio.portfolio.script_ledger import get_balance


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.from_date and getdate(filters.from_date) > getdate(filters.as_on_date):
		frappe.throw(_("From Date cannot be after As On Date"))
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data), get_summary(filters, data)


def get_columns():
	return [
		{"label": _("Script"), "fieldname": "script", "fieldtype": "Link", "options": "Script", "width": 150},
		{"label": _("Script Name"), "fieldname": "script_name", "fieldtype": "Data", "width": 160},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 140},
		{"label": _("Balance Qty"), "fieldname": "balance_qty", "fieldtype": "Float", "width": 110},
		{"label": _("Moving Rate"), "fieldname": "moving_rate", "fieldtype": "Float", "precision": 4, "width": 110},
		{"label": _("Holding Value"), "fieldname": "holding_value", "fieldtype": "Currency", "width": 130},
		{"label": _("Bought In Period"), "fieldname": "in_qty", "fieldtype": "Float", "width": 110},
		{"label": _("Sold In Period"), "fieldname": "out_qty", "fieldtype": "Float", "width": 110},
		{"label": _("Realised P&L In Period"), "fieldname": "profit_loss", "fieldtype": "Currency", "width": 140},
		{"label": _("First Purchase"), "fieldname": "first_purchase", "fieldtype": "Date", "width": 100},
		{"label": _("Last Transaction"), "fieldname": "last_posting_date", "fieldtype": "Date", "width": 110},
	]


def get_data(filters):
	conditions = ["sle.is_cancelled = 0", "sle.posting_date <= %(as_on_date)s"]
	if filters.company:
		conditions.append("sle.company = %(company)s")
	if filters.script:
		conditions.append("sle.script = %(script)s")
	where = " and ".join(conditions)
	from_date = filters.from_date or "1900-01-01"

	rows = frappe.db.sql(
		f"""
		select sle.script, s.script_name, sle.company,
			min(case when sle.transaction_type in ('Purchase', 'Split In', 'Merger In', 'Demerger In') then sle.posting_date end) as first_purchase,
			sum(case when sle.posting_date >= %(from_date)s and sle.transaction_type in ('Purchase', 'Bonus', 'Split In', 'Merger In', 'Demerger In')
				then sle.qty_change else 0 end) as in_qty,
			sum(case when sle.posting_date >= %(from_date)s and sle.transaction_type in ('Sale', 'Split Out', 'Merger Out', 'Demerger Out')
				then -sle.qty_change else 0 end) as out_qty,
			sum(case when sle.posting_date >= %(from_date)s then sle.profit_loss else 0 end) as profit_loss
		from `tabScript Ledger Entry` sle
		left join `tabScript` s on s.name = sle.script
		where {where}
		group by sle.script, s.script_name, sle.company
		order by sle.script, sle.company
		""",
		{**filters, "from_date": from_date},
		as_dict=True,
	)

	data = []
	for r in rows:
		bal = get_balance(r.script, r.company, filters.as_on_date)
		if not bal.qty and not flt(r.profit_loss) and not filters.show_zero:
			continue
		r.update(
			{
				"balance_qty": bal.qty,
				"moving_rate": bal.rate,
				"holding_value": bal.value,
				"last_posting_date": bal.last_posting_date,
			}
		)
		data.append(r)
	return data


def get_summary(filters, data):
	total_value = sum(flt(d.holding_value) for d in data)
	total_pl = sum(flt(d.profit_loss) for d in data)
	summary = [
		{"label": _("Scripts Held"), "value": len([d for d in data if flt(d.balance_qty)]), "datatype": "Int"},
		{"label": _("Holding Value"), "value": total_value, "datatype": "Currency"},
		{
			"label": _("Realised P&L In Period"),
			"value": total_pl,
			"datatype": "Currency",
			"indicator": "Blue" if total_pl >= 0 else "Red",
		},
	]

	if filters.company and not filters.script:
		accounts = frappe.db.sql_list(
			"select distinct holding_account from `tabScript Entry` where company=%s and docstatus=1",
			filters.company,
		)
		if accounts:
			gl = flt(
				frappe.db.sql(
					"""
					select sum(debit - credit) from `tabGL Entry`
					where company=%(company)s and account in %(accounts)s
						and posting_date <= %(as_on_date)s and is_cancelled=0
					""",
					{"company": filters.company, "accounts": tuple(accounts), "as_on_date": filters.as_on_date},
				)[0][0]
			)
			diff = flt(gl - total_value, 2)
			summary += [
				{"label": _("Capital Account GL Balance"), "value": gl, "datatype": "Currency"},
				{
					"label": _("Difference"),
					"value": diff,
					"datatype": "Currency",
					"indicator": "Blue" if abs(diff) < 0.01 else "Orange",
				},
			]
	return summary


def get_chart(data):
	held = sorted([d for d in data if flt(d.holding_value) > 0], key=lambda d: -flt(d.holding_value))[:10]
	if not held:
		return None
	return {
		"data": {
			"labels": [f"{d.script} ({d.company})" if len({x.company for x in held}) > 1 else d.script for d in held],
			"datasets": [{"name": _("Holding Value"), "values": [flt(d.holding_value, 2) for d in held]}],
		},
		"type": "bar",
		"fieldtype": "Currency",
		"colors": ["#2f9bd4"],
	}
