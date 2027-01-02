# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Script ledger: one row per qty or cost movement of a script in a company.

Rules (BRD "Moving Average Cost" and the Script Entry / Exit design):
- Cost of a sale is qty x moving rate of the script and company on the sale date (G1, G2).
- Lots (Script Entry) only track pending qty, reduced FIFO. Lot rate never drives cost.
- A sale cannot exceed the script balance on its date (G3), or be dated before the
  first purchase (G7).
- No transaction may be dated before the last transaction of the same script and
  company (G5, decision D3 "block"). On the same date, purchases come before sales,
  so a purchase, bonus or split-in is blocked on a date that already has a sale.
- Only the latest transaction of a script and company can be cancelled.

Holding value is kept to 2 decimals. Moving rate = holding value / balance qty.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, formatdate

QTY_TOLERANCE = 0.000001

INWARD_TYPES = ("Purchase", "Bonus", "Split In", "Merger In", "Demerger In")
OUTWARD_TYPES = ("Sale", "Split Out", "Merger Out", "Demerger Out")
# Corporate action types whose lots table moves qty out of the old lots
QTY_OUT_ACTIONS = ("Split", "Merger", "Demerger")


def lock_script(script):
	"""Row lock on the Script so two documents cannot move the same balance at once."""
	frappe.db.sql("select name from `tabScript` where name=%s for update", script)


def get_last_entry(script, company, before=None):
	"""Latest active ledger row of a script and company, optionally on or before a date."""
	conditions = ""
	values = {"script": script, "company": company}
	if before:
		conditions = "and posting_date <= %(before)s"
		values["before"] = getdate(before)

	rows = frappe.db.sql(
		f"""
		select name, posting_date, transaction_type, qty_after, valuation_rate, value_after, creation
		from `tabScript Ledger Entry`
		where script=%(script)s and company=%(company)s and is_cancelled=0 {conditions}
		order by posting_date desc, creation desc
		limit 1
		""",
		values,
		as_dict=True,
	)
	return rows[0] if rows else None


@frappe.whitelist()
def get_balance(script, company, posting_date=None):
	"""Qty, holding value and moving rate of a script and company as on a date (FR-01)."""
	last = get_last_entry(script, company, posting_date)
	if not last:
		return frappe._dict(qty=0.0, value=0.0, rate=0.0, last_posting_date=None)
	return frappe._dict(
		qty=flt(last.qty_after),
		value=flt(last.value_after, 2),
		rate=flt(last.valuation_rate),
		last_posting_date=last.posting_date,
	)


def get_first_purchase_date(script, company):
	return frappe.db.sql(
		"""
		select min(posting_date) from `tabScript Ledger Entry`
		where script=%s and company=%s and is_cancelled=0
			and transaction_type in ('Purchase', 'Split In', 'Merger In', 'Demerger In')
		""",
		(script, company),
	)[0][0]


def validate_posting_date(script, company, posting_date, transaction_type, ignore_voucher=None):
	"""Block back-dated transactions (G5) and keep purchases before sales on one date."""
	posting_date = getdate(posting_date)
	last = get_last_entry(script, company)
	if not last:
		return

	if posting_date < getdate(last.posting_date):
		frappe.throw(
			_(
				"Back-dated entry not allowed. The last transaction of Script {0} in {1} is dated {2}. "
				"This document is dated {3}. Cancel the later transactions first, or use a date on or after {2}."
			).format(
				frappe.bold(script), frappe.bold(company), formatdate(last.posting_date), formatdate(posting_date)
			),
			title=_("Back-dated Entry"),
		)

	if transaction_type in INWARD_TYPES and posting_date == getdate(last.posting_date):
		sale_on_date = frappe.db.exists(
			"Script Ledger Entry",
			{
				"script": script,
				"company": company,
				"posting_date": posting_date,
				"transaction_type": ("in", OUTWARD_TYPES),
				"is_cancelled": 0,
				"voucher_no": ("!=", ignore_voucher or ""),
			},
		)
		if sale_on_date:
			frappe.throw(
				_(
					"A sale of Script {0} is already posted on {1}. Purchases count before sales on the same "
					"date, so a purchase or bonus on this date would change that sale's cost. Use a later date."
				).format(frappe.bold(script), formatdate(posting_date)),
				title=_("Back-dated Entry"),
			)


def make_ledger_entry(
	voucher,
	transaction_type,
	qty_change,
	value_change,
	posting_date,
	script=None,
	company=None,
	txn_rate=0.0,
	txn_amount=0.0,
	profit_loss=0.0,
):
	"""Append one ledger row with running balance. Caller must have locked the script."""
	script = script or voucher.script
	company = company or voucher.company
	last = get_balance(script, company)

	qty_after = flt(last.qty + flt(qty_change), 9)
	value_after = flt(last.value + flt(value_change), 2)

	if qty_after < -QTY_TOLERANCE:
		frappe.throw(
			_("Script {0} balance in {1} would go negative ({2}).").format(
				frappe.bold(script), frappe.bold(company), qty_after
			)
		)
	if abs(qty_after) <= QTY_TOLERANCE:
		qty_after = 0.0
		value_after = 0.0

	rate = flt(value_after / qty_after, 9) if qty_after else 0.0

	sle = frappe.get_doc(
		{
			"doctype": "Script Ledger Entry",
			"posting_date": posting_date,
			"script": script,
			"company": company,
			"transaction_type": transaction_type,
			"voucher_type": voucher.doctype,
			"voucher_no": voucher.name,
			"qty_change": flt(qty_change, 9),
			"txn_rate": flt(txn_rate, 9),
			"txn_amount": flt(txn_amount, 2),
			"value_change": flt(value_change, 2),
			"profit_loss": flt(profit_loss, 2),
			"qty_after": qty_after,
			"valuation_rate": rate,
			"value_after": value_after,
		}
	)
	sle.flags.ignore_permissions = True
	sle.insert()
	return sle


def cancel_ledger_entries(voucher):
	"""Mark a voucher's ledger rows cancelled. Only the latest transaction may be cancelled."""
	rows = frappe.get_all(
		"Script Ledger Entry",
		filters={"voucher_type": voucher.doctype, "voucher_no": voucher.name, "is_cancelled": 0},
		fields=["name", "script", "company", "posting_date", "creation"],
	)
	for row in rows:
		later = frappe.db.sql(
			"""
			select voucher_type, voucher_no from `tabScript Ledger Entry`
			where script=%(script)s and company=%(company)s and is_cancelled=0
			  and not (voucher_type=%(vt)s and voucher_no=%(vn)s)
			  and (posting_date > %(d)s or (posting_date = %(d)s and creation > %(c)s))
			order by posting_date, creation
			limit 1
			""",
			{
				"script": row.script,
				"company": row.company,
				"vt": voucher.doctype,
				"vn": voucher.name,
				"d": row.posting_date,
				"c": row.creation,
			},
			as_dict=True,
		)
		if later:
			frappe.throw(
				_(
					"Cannot cancel. {0} {1} of Script {2} is posted after this document. "
					"Cancel the later transactions first, latest first."
				).format(later[0].voucher_type, frappe.bold(later[0].voucher_no), frappe.bold(row.script)),
				title=_("Later Transactions Exist"),
			)

	for row in rows:
		frappe.db.set_value("Script Ledger Entry", row.name, "is_cancelled", 1, update_modified=False)

	return {r.script for r in rows}


def update_script_balance(script):
	"""Refresh the cached total balance fields on the Script master (all companies)."""
	companies = frappe.db.sql_list(
		"select distinct company from `tabScript Ledger Entry` where script=%s and is_cancelled=0",
		script,
	)
	total_qty = total_value = 0.0
	for company in companies:
		bal = get_balance(script, company)
		total_qty += bal.qty
		total_value += bal.value

	total_qty = flt(total_qty, 9)
	total_value = flt(total_value, 2)
	frappe.db.set_value(
		"Script",
		script,
		{
			"balance_qty": total_qty,
			"holding_value": total_value,
			"moving_rate": flt(total_value / total_qty, 9) if total_qty else 0.0,
		},
	)


def get_open_lots(script, company, posting_date=None, for_update=False):
	"""Submitted Script Entry lots with pending qty, oldest first (FIFO)."""
	conditions = ""
	values = {"script": script, "company": company}
	if posting_date:
		conditions = "and posting_date <= %(posting_date)s"
		values["posting_date"] = getdate(posting_date)
	lock = "for update" if for_update else ""
	return frappe.db.sql(
		f"""
		select name, posting_date, entry_price, pending_qty, holding_account
		from `tabScript Entry`
		where script=%(script)s and company=%(company)s and docstatus=1 and pending_qty > 0
		{conditions}
		order by posting_date, creation
		{lock}
		""",
		values,
		as_dict=True,
	)


def allocate_fifo(script, company, qty, posting_date, for_update=False):
	"""Return [{script_entry, entry_date, entry_rate, pending_before, qty, pending_after, holding_account}]."""
	remaining = flt(qty, 9)
	allocation = []
	for lot in get_open_lots(script, company, posting_date, for_update=for_update):
		if remaining <= QTY_TOLERANCE:
			break
		take = min(flt(lot.pending_qty, 9), remaining)
		allocation.append(
			frappe._dict(
				script_entry=lot.name,
				entry_date=lot.posting_date,
				entry_rate=flt(lot.entry_price),
				pending_before=flt(lot.pending_qty, 9),
				qty=flt(take, 9),
				pending_after=flt(lot.pending_qty - take, 9),
				holding_account=lot.holding_account,
			)
		)
		remaining = flt(remaining - take, 9)

	if remaining > QTY_TOLERANCE:
		frappe.throw(
			_(
				"Open lots of Script {0} in {1} cover only {2} qty, short by {3}. "
				"Lot pending qty does not match the script balance, run Rebuild Balance on the Script."
			).format(frappe.bold(script), frappe.bold(company), flt(qty - remaining, 4), flt(remaining, 4))
		)
	return allocation


def refresh_lot(entry_name):
	"""Recompute exited and pending qty of one Script Entry from submitted exits and corporate actions."""
	entry = frappe.db.get_value("Script Entry", entry_name, ["qty", "docstatus"], as_dict=True)
	if not entry:
		return

	bonus_qty = flt(
		frappe.db.sql(
			"""
			select sum(l.qty_change) from `tabScript Corporate Action Lot` l
			join `tabScript Corporate Action` a on a.name = l.parent
			where l.script_entry=%s and a.docstatus=1 and a.action_type='Bonus'
			""",
			entry_name,
		)[0][0]
	)
	entry.bonus_qty = bonus_qty

	exited = flt(
		frappe.db.sql(
			"""
			select sum(l.qty) from `tabScript Exit Lot` l
			join `tabScript Exit` e on e.name = l.parent
			where l.script_entry=%s and e.docstatus=1
			""",
			entry_name,
		)[0][0]
	)
	split_out = flt(
		frappe.db.sql(
			"""
			select -sum(l.qty_change) from `tabScript Corporate Action Lot` l
			join `tabScript Corporate Action` a on a.name = l.parent
			where l.script_entry=%s and a.docstatus=1 and a.action_type in %s
			""",
			(entry_name, QTY_OUT_ACTIONS),
		)[0][0]
	)
	total_qty = flt(entry.qty) + flt(entry.bonus_qty)
	pending = flt(total_qty - exited - split_out, 9)
	if abs(pending) <= QTY_TOLERANCE:
		pending = 0.0

	if entry.docstatus == 2:
		status = "Cancelled"
	elif entry.docstatus == 0:
		status = "Draft"
	elif pending <= QTY_TOLERANCE:
		status = "Exited"
	elif pending < total_qty - QTY_TOLERANCE:
		status = "Partially Exited"
	else:
		status = "Holding"

	values = {
		"bonus_qty": flt(bonus_qty, 9),
		"is_bonus_applied": 1 if bonus_qty else 0,
		"total_qty": total_qty,
		"exited_qty": flt(exited + split_out, 9),
		"pending_qty": pending,
		"status": status,
	}
	frappe.db.set_value("Script Entry", entry_name, values, update_modified=False)
	return values


def get_settings():
	return frappe.get_cached_doc("Portfolio Settings")


def make_journal_entry(voucher, posting_date, rows, remark=None):
	"""Create and submit a JV. rows: [{account, debit, credit}]. Zero lines are dropped."""
	import erpnext

	cost_center = erpnext.get_default_cost_center(voucher.company)
	jv = frappe.new_doc("Journal Entry")
	jv.voucher_type = "Journal Entry"
	jv.company = voucher.company
	jv.posting_date = posting_date
	jv.cheque_no = voucher.name
	jv.cheque_date = posting_date
	jv.user_remark = remark or _("{0} {1}, Script {2}").format(voucher.doctype, voucher.name, voucher.script)

	for row in rows:
		debit, credit = flt(row.get("debit"), 2), flt(row.get("credit"), 2)
		if not debit and not credit:
			continue
		if not row.get("account"):
			frappe.throw(_("Account missing for a journal line of {0}").format(voucher.name))
		jv.append(
			"accounts",
			{
				"account": row["account"],
				"debit_in_account_currency": debit,
				"credit_in_account_currency": credit,
				"cost_center": cost_center,
			},
		)

	jv.flags.ignore_permissions = True
	jv.insert()
	jv.submit()
	return jv.name


def cancel_journal_entry(jv_name):
	if jv_name and frappe.db.get_value("Journal Entry", jv_name, "docstatus") == 1:
		jv = frappe.get_doc("Journal Entry", jv_name)
		jv.flags.ignore_permissions = True
		jv.flags.ignore_links = True
		jv.cancel()


@frappe.whitelist()
def rebuild_script_balance(script):
	"""Repair tool: recompute every lot's pending qty and the Script cache from submitted documents."""
	frappe.only_for(("System Manager", "Accounts Manager"))
	for name in frappe.get_all("Script Entry", filters={"script": script, "docstatus": 1}, pluck="name"):
		refresh_lot(name)
	update_script_balance(script)
	return get_holdings(script)


@frappe.whitelist()
def get_holdings(script):
	"""Data for the Holdings section on the Script form."""
	frappe.has_permission("Script", "read", script, throw=True)
	lots = frappe.get_all(
		"Script Entry",
		filters={"script": script, "docstatus": 1, "pending_qty": (">", 0)},
		fields=[
			"name",
			"company",
			"posting_date",
			"qty",
			"bonus_qty",
			"pending_qty",
			"entry_price",
			"status",
			"holding_account",
		],
		order_by="company, posting_date, creation",
	)
	balances = {}
	for company in {l.company for l in lots} | set(
		frappe.db.sql_list(
			"select distinct company from `tabScript Ledger Entry` where script=%s and is_cancelled=0", script
		)
	):
		balances[company] = get_balance(script, company)

	mismatch = []
	for company, bal in balances.items():
		lot_qty = sum(flt(l.pending_qty) for l in lots if l.company == company)
		if abs(lot_qty - bal.qty) > 0.0001:
			mismatch.append({"company": company, "lot_qty": lot_qty, "ledger_qty": bal.qty})

	balance_rows = [
		{"company": c, "qty": b.qty, "rate": b.rate, "value": b.value, "last_posting_date": b.last_posting_date}
		for c, b in sorted(balances.items())
	]
	return {"lots": lots, "balances": balance_rows, "mismatch": mismatch}


def delete_cancelled_ledger(voucher):
	"""Called from on_trash of a cancelled voucher so it can be deleted."""
	frappe.db.delete(
		"Script Ledger Entry", {"voucher_type": voucher.doctype, "voucher_no": voucher.name, "is_cancelled": 1}
	)
