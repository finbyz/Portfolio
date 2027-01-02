# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Script Trade Book (new flow). Reads Script Ledger Entry only, so cost of sale and
realised profit are the stored values posted in the exit JV (FR-07).
The old Script-Wise Trade Book Report on Investment Portfolio is unchanged.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from portfolio.portfolio.script_ledger import get_balance


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date cannot be after To Date"))
	data, summary = get_data(filters)
	return get_columns(), data, None, None, summary


def get_columns():
	return [
		{"label": _("Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 95},
		{"label": _("Script"), "fieldname": "script", "fieldtype": "Link", "options": "Script", "width": 140},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 130},
		{"label": _("Type"), "fieldname": "transaction_type", "fieldtype": "Data", "width": 110},
		{"label": _("Voucher Type"), "fieldname": "voucher_type", "fieldtype": "Data", "width": 100, "hidden": 1},
		{"label": _("Voucher"), "fieldname": "voucher_no", "fieldtype": "Dynamic Link", "options": "voucher_type", "width": 150},
		{"label": _("In Qty"), "fieldname": "in_qty", "fieldtype": "Float", "width": 90},
		{"label": _("Purchase Rate"), "fieldname": "purchase_price", "fieldtype": "Float", "precision": 4, "width": 110},
		{"label": _("Additional Entry Charges"), "fieldname": "purchase_charges", "fieldtype": "Currency", "width": 150},
		{"label": _("Total Cost of Purchase"), "fieldname": "cost_added", "fieldtype": "Currency", "width": 140},
		{"label": _("Out Qty"), "fieldname": "out_qty", "fieldtype": "Float", "width": 90},
		{"label": _("Sale Rate"), "fieldname": "sale_price", "fieldtype": "Float", "precision": 4, "width": 100},
		{"label": _("Additional Exit Charges"), "fieldname": "sale_charges", "fieldtype": "Currency", "width": 150},
		{"label": _("Total Selling Value"), "fieldname": "txn_amount", "fieldtype": "Currency", "width": 130},
		{"label": _("Cost of Script Sale"), "fieldname": "cost_of_sale", "fieldtype": "Currency", "width": 115},
		{"label": _("Realised P&L"), "fieldname": "profit_loss", "fieldtype": "Currency", "width": 115},
		{"label": _("Balance Qty"), "fieldname": "qty_after", "fieldtype": "Float", "width": 100},
		{"label": _("Moving Rate"), "fieldname": "valuation_rate", "fieldtype": "Float", "precision": 4, "width": 105},
		{"label": _("Holding Value"), "fieldname": "value_after", "fieldtype": "Currency", "width": 125},
	]


def get_data(filters):
	conditions = ["is_cancelled = 0", "posting_date <= %(to_date)s"]
	if filters.company:
		conditions.append("company = %(company)s")
	if filters.script:
		conditions.append("script = %(script)s")
	where = " and ".join(conditions)

	pairs = frappe.db.sql(
		f"select distinct script, company from `tabScript Ledger Entry` where {where} order by script, company",
		filters,
		as_dict=True,
	)

	charges = get_charges(filters)
	data = []
	total_pl = total_cost = total_proceeds = 0.0
	sales = 0
	for pair in pairs:
		opening = get_balance(pair.script, pair.company, add_days(filters.from_date, -1))
		rows = frappe.db.sql(
			"""
			select posting_date, script, company, transaction_type, voucher_type, voucher_no, qty_change,
				txn_rate, txn_amount, value_change, profit_loss, qty_after, valuation_rate, value_after
			from `tabScript Ledger Entry`
			where is_cancelled=0 and script=%(script)s and company=%(company)s
				and posting_date between %(from_date)s and %(to_date)s
			order by posting_date, creation
			""",
			{**filters, "script": pair.script, "company": pair.company},
			as_dict=True,
		)
		if not rows and not opening.qty:
			continue

		data.append(
			{
				"script": pair.script,
				"company": pair.company,
				"transaction_type": _("Opening"),
				"qty_after": opening.qty,
				"valuation_rate": opening.rate,
				"value_after": opening.value,
				"bold": 1,
			}
		)
		script_pl = 0.0
		for r in rows:
			qty = flt(r.qty_change)
			r.in_qty = qty if qty > 0 else 0
			r.out_qty = -qty if qty < 0 else 0
			if r.in_qty:
				# Purchase, Split In, Merger In and Demerger In carry a cost rate; Bonus has none
				r.purchase_price = flt(r.txn_rate) or None
				r.purchase_charges = charges.get(r.voucher_no)
				# Price x qty, plus charges when Portfolio Settings adds them to cost
				r.cost_added = flt(r.value_change) or None
			if r.transaction_type != "Sale":
				r.txn_amount = None
			else:
				r.sale_price = flt(r.txn_rate)
				r.sale_charges = charges.get(r.voucher_no)
				r.cost_of_sale = -flt(r.value_change)
				total_cost += r.cost_of_sale
				total_proceeds += flt(r.txn_amount)
				sales += 1
			script_pl += flt(r.profit_loss)
			data.append(r)

		last = rows[-1] if rows else frappe._dict(
			qty_after=opening.qty, valuation_rate=opening.rate, value_after=opening.value
		)
		data.append(
			{
				"script": pair.script,
				"company": pair.company,
				"transaction_type": _("Closing"),
				"profit_loss": script_pl,
				"qty_after": last.qty_after,
				"valuation_rate": last.valuation_rate,
				"value_after": last.value_after,
				"bold": 1,
			}
		)
		data.append({})
		total_pl += script_pl

	summary = [
		{"label": _("Sales"), "value": sales, "datatype": "Int"},
		{"label": _("Total Selling Value"), "value": total_proceeds, "datatype": "Currency"},
		{"label": _("Cost of Script Sale"), "value": total_cost, "datatype": "Currency"},
		{
			"label": _("Realised Profit / Loss"),
			"value": total_pl,
			"datatype": "Currency",
			"indicator": "Blue" if total_pl >= 0 else "Red",
		},
	]
	return data, summary


def get_charges(filters):
	"""Entry charges of purchases and exit charges of sales, by voucher."""
	purchase = frappe.db.sql(
		f"""
		select name, entry_charges from `tabScript Entry`
		where docstatus=1 and entry_type='Purchase' and posting_date between %(from_date)s and %(to_date)s
		{"and company=%(company)s" if filters.company else ""} {"and script=%(script)s" if filters.script else ""}
		""",
		filters,
	)
	sale = frappe.db.sql(
		f"""
		select name, exit_charges from `tabScript Exit`
		where docstatus=1 and exit_date between %(from_date)s and %(to_date)s
		{"and company=%(company)s" if filters.company else ""} {"and script=%(script)s" if filters.script else ""}
		""",
		filters,
	)
	return {name: flt(amount) or None for name, amount in purchase + sale}
