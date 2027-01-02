# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Checks for Bonus, Split, Exit, Merger and Demerger (Script Entry / Exit flow).

Everything runs in one transaction and is rolled back at the end, so no data is left
on the site. Run with:

    bench --site <site> execute portfolio.portfolio.doctype.script_corporate_action.check_corporate_actions.run

Pass a company and accounts that exist on the site with `kwargs`, for example
    --kwargs "{'company': 'Testing', 'holding': '...', 'bank': '...', 'profit': '...'}"
"""

import traceback

import frappe
from frappe.utils import flt

from portfolio.portfolio import script_ledger as sl

# Company and accounts of the site under test, passed to run()
CFG = frappe._dict(company=None, holding=None, bank=None, profit=None)


def run(company=None, holding=None, bank=None, profit=None, only=None):
	CFG.update({k: v for k, v in dict(company=company, holding=holding, bank=bank, profit=profit).items() if v})
	missing = [k for k, v in CFG.items() if not v]
	if missing:
		print(f"Pass {', '.join(missing)} (a test company and its holding, bank and profit accounts).")
		return
	frappe.flags.mute_messages = True
	tests = [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]
	if only:
		tests = [(n, f) for n, f in tests if only in n]
	results = []
	try:
		for name, fn in tests:
			frappe.db.savepoint("ca_check")
			try:
				fn()
				results.append((name, "PASS", ""))
			except Exception as e:
				results.append((name, "FAIL", f"{e}\n{traceback.format_exc(limit=3)}"))
				frappe.db.rollback(save_point="ca_check")
	finally:
		frappe.db.rollback()
		frappe.flags.mute_messages = False

	for name, status, msg in results:
		print(f"{status}  {name}")
		if msg:
			print("      " + msg.replace("\n", "\n      "))
	print(f"\n{sum(1 for r in results if r[1] == 'PASS')} passed, {sum(1 for r in results if r[1] == 'FAIL')} failed")


# ---------------------------------------------------------------- helpers

_seq = [0]


def scrip(label):
	_seq[0] += 1
	name = f"ZT {label} {frappe.generate_hash(length=5)}"
	frappe.get_doc({"doctype": "Script", "script_name": name, "script_code": name}).insert()
	return name


def entry(script, date, qty, price):
	doc = frappe.get_doc(
		{
			"doctype": "Script Entry",
			"company": CFG.company,
			"script": script,
			"posting_date": date,
			"qty": qty,
			"entry_price": price,
			"total_cost_of_ownership": flt(qty * price, 2),
			"is_existing": 1,
			"holding_account": CFG.holding,
		}
	)
	doc.insert()
	doc.submit()
	return doc


def sale(script, date, qty, price):
	doc = frappe.get_doc(
		{
			"doctype": "Script Exit",
			"company": CFG.company,
			"script": script,
			"exit_date": date,
			"exit_qty": qty,
			"exit_price": price,
			"bank_account": CFG.bank,
			"holding_account": CFG.holding,
			"profit_account": CFG.profit,
		}
	)
	doc.insert()
	doc.submit()
	return doc


def action(action_type, script, date, rows=None, ratio=None, submit=True):
	doc = frappe.get_doc(
		{
			"doctype": "Script Corporate Action",
			"action_type": action_type,
			"company": CFG.company,
			"script": script,
			"posting_date": date,
			"ratio": ratio,
			"demerger_rows" if action_type == "Demerger" else "scrip_rows": rows or [],
		}
	)
	doc.insert()
	if submit:
		doc.submit()
	return doc


def bal(script, date=None):
	return sl.get_balance(script, CFG.company, date)


def lot(name):
	return frappe.db.get_value("Script Entry", name, ["pending_qty", "status", "docstatus"], as_dict=True)


def eq(actual, expected, what, places=2):
	if abs(flt(actual) - flt(expected)) > 10 ** -places / 2:
		raise AssertionError(f"{what}: expected {expected}, got {actual}")


def raises(fn, text):
	try:
		fn()
	except frappe.ValidationError as e:
		if text.lower() not in str(e).lower():
			raise AssertionError(f"Blocked, but with another message: {e}")
		return
	raise AssertionError(f"Not blocked, expected a message with '{text}'")


def ca_entries(action_name):
	return frappe.get_all(
		"Script Entry",
		filters={"corporate_action": action_name},
		fields=["name", "script", "qty", "entry_price", "cost_amount", "docstatus", "converted_from",
			"original_purchase_date", "entry_type"],
		order_by="creation",
	)


# ---------------------------------------------------------------- existing flow (regression)


def test_bonus_and_cancel():
	a = scrip("BON")
	e = entry(a, "2026-06-01", 100, 10)
	ca = action("Bonus", a, "2026-06-02", ratio=1)
	eq(bal(a).qty, 200, "qty after bonus")
	eq(bal(a).value, 1000, "value after bonus")
	eq(lot(e.name).pending_qty, 200, "lot pending after bonus")
	ca.cancel()
	eq(bal(a).qty, 100, "qty after bonus cancel")
	eq(lot(e.name).pending_qty, 100, "lot pending after bonus cancel")


def test_split_button_and_cancel():
	from portfolio.portfolio.doctype.script_entry.script_entry import process_split

	a, b = scrip("SPA"), scrip("SPB")
	e = entry(a, "2026-06-01", 100, 10)
	e.reload()
	e.split_date = "2026-06-05"
	e.append("split_rows", {"script": b, "percentage": 100, "qty": 50, "amount": 1000})
	e.save()
	new = process_split(e.name)
	eq(bal(a).qty, 0, "old qty after split")
	eq(bal(b).qty, 50, "new qty after split")
	eq(bal(b).value, 1000, "new value after split")
	action_name = frappe.db.get_value("Script Entry", e.name, "split_action")
	frappe.get_doc("Script Corporate Action", action_name).cancel()
	eq(bal(a).qty, 100, "old qty after split cancel")
	eq(lot(e.name).pending_qty, 100, "lot pending after split cancel")
	eq(lot(new[0]).docstatus, 2, "new lot cancelled")


def test_exit_fifo_cost_and_cancel():
	a = scrip("EXT")
	e1 = entry(a, "2026-06-01", 100, 10)
	e2 = entry(a, "2026-06-02", 100, 20)
	x = sale(a, "2026-06-03", 150, 30)
	eq(x.cost_amount, 2250, "cost at moving rate")
	eq(x.profit_loss, 2250, "profit")
	eq(lot(e1.name).pending_qty, 0, "lot 1 FIFO")
	eq(lot(e2.name).pending_qty, 50, "lot 2 FIFO")
	x.cancel()
	eq(lot(e1.name).pending_qty, 100, "lot 1 after exit cancel")
	eq(bal(a).qty, 200, "qty after exit cancel")


def test_exited_lot_stays_closed_on_update():
	a = scrip("UPD")
	e = entry(a, "2026-06-01", 100, 10)
	sale(a, "2026-06-02", 100, 12)
	doc = frappe.get_doc("Script Entry", e.name)
	doc.post_split_qty = 5
	doc.save()
	eq(lot(e.name).pending_qty, 0, "pending after Update")
	if lot(e.name).status != "Exited":
		raise AssertionError(f"status after Update: {lot(e.name).status}")


# ---------------------------------------------------------------- merger and demerger


def merger(new, rows, date, submit=True):
	"""rows: [(old_scrip, new_shares, old_shares)]"""
	return action(
		"Merger", new, date, [{"script": s, "new_shares": n, "old_shares": o} for s, n, o in rows], submit=submit
	)


def demerger(old, rows, date, submit=True):
	"""rows: [(scrip, cost_percent)] for 1:1, or [(scrip, new_ratio, old_ratio, cost_percent)]."""
	return action(
		"Demerger",
		old,
		date,
		[
			{"script": r[0], "cost_percent": r[-1], "new_shares": r[1] if len(r) == 4 else 1,
				"old_shares": r[2] if len(r) == 4 else 1}
			for r in rows
		],
		submit=submit,
	)


def test_merger_two_scrips_cost_unchanged():
	a, b, c = scrip("MA"), scrip("MB"), scrip("MC")
	a1 = entry(a, "2026-06-01", 30, 100)
	a2 = entry(a, "2026-06-02", 20, 110)
	b1 = entry(b, "2026-06-01", 50, 40)
	sale(a, "2026-06-03", 10, 120)  # cost 10 x 104 = 1040, FIFO from a1
	before = bal(a).value + bal(b).value
	eq(before, 6160, "value before merger")
	ca = merger(c, [(a, 1, 1), (b, 1, 2)], "2026-06-05")
	eq(bal(a).qty, 0, "old A qty")
	eq(bal(b).qty, 0, "old B qty")
	eq(bal(c).qty, 20 + 20 + 25, "new C qty")
	eq(bal(c).value, before, "total cost unchanged")
	new = ca_entries(ca.name)
	if len(new) != 1:
		raise AssertionError(f"Merger must create one new entry, got {len(new)}")
	n = new[0]
	eq(n.qty, 65, "one entry with the whole new qty")
	eq(n.cost_amount, before, "one entry with the whole cost")
	if str(n.original_purchase_date) != "2026-06-01":
		raise AssertionError(f"original purchase date should be the oldest: {n.original_purchase_date}")
	if n.entry_type != "Merger" or n.script != c:
		raise AssertionError(f"wrong entry: {n}")
	if {r.new_entry for r in frappe.get_doc("Script Corporate Action", ca.name).conversions} != {n.name}:
		raise AssertionError("conversion rows not linked to the new entry")
	for old in (a1, a2, b1):
		if lot(old.name).status != "Exited" or flt(lot(old.name).pending_qty):
			raise AssertionError(f"old lot {old.name} not closed: {lot(old.name)}")
	if frappe.db.exists("Journal Entry", {"cheque_no": ca.name}):
		raise AssertionError("a Journal Entry was posted")


def test_demerger_80_20_no_paise_lost():
	r, j = scrip("DR"), scrip("DJ")
	entry(r, "2026-06-01", 7, 101.37)
	entry(r, "2026-06-02", 11, 99.99)
	entry(r, "2026-06-03", 13, 103.03)
	before = bal(r).value
	ca = demerger(r, [(r, 80), (j, 20)], "2026-06-05")
	eq(bal(r).qty, 31, "R qty unchanged")
	eq(bal(j).qty, 31, "J same qty as the old holding")
	eq(bal(r).value + bal(j).value, before, "total cost")
	eq(bal(j).value, flt(before * 0.2, 2), "J cost is 20%", places=1)
	per_lot = {}
	for row in ca.conversions:
		per_lot.setdefault(row.old_entry, [row.old_cost, 0])[1] += flt(row.new_cost)
	for name, (old_cost, new_cost) in per_lot.items():
		eq(new_cost, old_cost, f"cost of lot {name} kept")


def test_partly_sold_only_balance_moves():
	a, c = scrip("PA"), scrip("PC")
	e = entry(a, "2026-06-01", 100, 10)
	sale(a, "2026-06-02", 40, 15)
	ca = merger(c, [(a, 1, 1)], "2026-06-03")
	new = ca_entries(ca.name)
	eq(new[0].qty, 60, "only unsold 60 moves")
	eq(bal(c).value, 600, "cost of 60")
	eq(lot(e.name).pending_qty, 0, "old lot closed")


def test_rounding_two_lots_of_15_one_for_two():
	# Rounded on the total: one new entry of 15; the preview gives the extra share to the oldest lot
	a, c = scrip("RA"), scrip("RC")
	e1 = entry(a, "2026-06-01", 15, 10)
	e2 = entry(a, "2026-06-02", 15, 10)
	ca = merger(c, [(a, 1, 2)], "2026-06-03")
	eq(ca_entries(ca.name)[0].qty, 15, "merger qty on total")
	eq(bal(c).value, 300, "full cost on whole shares")
	q = {r.old_entry: r.new_qty for r in ca.conversions}
	eq(q[e1.name], 8, "oldest lot gets the extra share")
	eq(q[e2.name], 7, "second lot")


def test_cancel_restores_then_blocked_after_sale():
	a, c = scrip("CA"), scrip("CC")
	e1 = entry(a, "2026-06-01", 10, 10)
	e2 = entry(a, "2026-06-02", 20, 20)
	ca = merger(c, [(a, 1, 1)], "2026-06-03")
	ca.cancel()
	eq(lot(e1.name).pending_qty, 10, "lot 1 restored")
	eq(lot(e2.name).pending_qty, 20, "lot 2 restored")
	eq(bal(a).value, 500, "old value restored")
	eq(bal(c).qty, 0, "new scrip back to 0")
	if any(n.docstatus != 2 for n in ca_entries(ca.name)):
		raise AssertionError("new entries not cancelled")

	ca2 = merger(c, [(a, 1, 1)], "2026-06-03")  # can be done again after cancel
	sale(c, "2026-06-04", 5, 30)
	raises(lambda: frappe.get_doc("Script Corporate Action", ca2.name).cancel(), "sold")
	eq(lot(e1.name).pending_qty, 0, "old lot still closed after blocked cancel")


def test_bonus_then_demerger_then_sale():
	a, n = scrip("BA"), scrip("BN")
	entry(a, "2026-06-01", 100, 50)
	action("Bonus", a, "2026-06-02", ratio=1)
	demerger(a, [(a, 60), (n, 40)], "2026-06-03")
	eq(bal(a).qty, 200, "A qty after bonus and demerger")
	eq(bal(a).value, 3000, "A cost 60%")
	eq(bal(n).qty, 200, "N same qty as A")
	eq(bal(n).value, 2000, "N cost 40%")
	x = sale(n, "2026-06-04", 20, 50)
	eq(x.cost_amount, 200, "N cost of sale at 10 each")
	eq(x.profit_loss, 800, "N gain")
	y = sale(a, "2026-06-04", 50, 20)
	eq(y.cost_amount, 750, "A cost of sale at 15 each")
	eq(y.profit_loss, 250, "A gain")


def test_reports_before_and_after_record_date():
	from portfolio.portfolio.report.script_holdings import script_holdings
	from portfolio.portfolio.report.script_trade_book import script_trade_book

	a, c = scrip("XA"), scrip("XC")
	entry(a, "2026-06-01", 10, 10)
	merger(c, [(a, 1, 1)], "2026-06-05")

	def holding(script, date):
		rows = script_holdings.execute({"company": CFG.company, "script": script, "as_on_date": date})[1]
		return flt(rows[0].balance_qty) if rows else 0

	eq(holding(a, "2026-06-04"), 10, "old scrip before record date")
	eq(holding(c, "2026-06-04"), 0, "new scrip before record date")
	eq(holding(a, "2026-06-05"), 0, "old scrip from record date")
	eq(holding(c, "2026-06-05"), 10, "new scrip from record date")

	book = script_trade_book.execute(
		{"company": CFG.company, "from_date": "2026-06-01", "to_date": "2026-06-30"}
	)[1]
	types = {(r.get("script"), r.get("transaction_type")) for r in book}
	if (a, "Merger Out") not in types or (c, "Merger In") not in types:
		raise AssertionError(f"trade book rows missing: {[t for t in types if t[0] in (a, c)]}")
	if any(r.get("transaction_type") in ("Merger Out", "Merger In") and r.get("cost_of_sale") for r in book):
		raise AssertionError("merger rows counted as a sale")


def test_blocks():
	a, b, c = scrip("VA"), scrip("VB"), scrip("VC")
	entry(a, "2026-06-01", 10, 10)
	sale(a, "2026-06-05", 2, 12)
	raises(lambda: merger(c, [(a, 1, 1)], "2026-06-03", submit=False), "after the record date")
	raises(lambda: demerger(a, [(a, 70), (b, 20)], "2026-06-06", submit=False), "total 100")
	raises(lambda: merger(a, [(a, 1, 1)], "2026-06-06", submit=False), "cannot also be")
	raises(lambda: merger(c, [(a, 1, 0)], "2026-06-06", submit=False), "greater than 0")

	d = scrip("VD")
	entry(d, "2026-06-01", 1, 10)
	raises(lambda: merger(c, [(d, 1, 2)], "2026-06-02", submit=False), "less than one")

	ca = merger(c, [(a, 1, 1)], "2026-06-06")
	raises(lambda: merger(c, [(b, 1, 1)], "2026-06-06", submit=False), "already records")
	old = ca.lots[0].script_entry
	raises(lambda: frappe.get_doc("Script Entry", old).cancel(), "cancel")


def test_old_lot_never_reopens_on_save():
	a, c = scrip("OA"), scrip("OC")
	e = entry(a, "2026-06-01", 10, 10)
	merger(c, [(a, 1, 1)], "2026-06-02")
	doc = frappe.get_doc("Script Entry", e.name)
	doc.post_split_qty = 3
	doc.save()
	eq(lot(e.name).pending_qty, 0, "pending after save")
	if lot(e.name).status != "Exited":
		raise AssertionError(f"status after save: {lot(e.name).status}")
	from portfolio.portfolio.doctype.script_entry.script_entry import process_split

	raises(lambda: process_split(e.name), "Holding or Partially Exited")


def test_error_mid_submit_changes_nothing():
	r, j = scrip("ER"), scrip("EJ")
	e = entry(r, "2026-06-01", 10, 10)
	entry(j, "2026-06-01", 10, 10)
	sale(j, "2026-06-05", 1, 10)  # sale of the new scrip on the record date blocks its new entry
	frappe.db.savepoint("mid")
	try:
		demerger(r, [(r, 50), (j, 50)], "2026-06-05")
	except frappe.ValidationError:
		frappe.db.rollback(save_point="mid")  # what Frappe does for the whole request
	else:
		raise AssertionError("submit was not blocked")
	eq(lot(e.name).pending_qty, 10, "old lot unchanged")
	eq(bal(r).qty, 10, "old balance unchanged")
	if frappe.db.count("Script Entry", {"converted_from": e.name}):
		raise AssertionError("a new entry was left behind")


def test_allowed_users_setting():
	from portfolio.portfolio.doctype.script_corporate_action.script_corporate_action import can_manage_conversion

	settings = frappe.get_single("Portfolio Settings")
	settings.set("corporate_action_users", [])
	settings.save()
	if not can_manage_conversion("Guest"):
		raise AssertionError("empty list should allow everyone")
	settings.append("corporate_action_users", {"user": "Administrator"})
	settings.save()
	if can_manage_conversion("Guest"):
		raise AssertionError("user not in the list was allowed")
	if not can_manage_conversion("Administrator"):
		raise AssertionError("Administrator must always be allowed")


def test_ratio_text():
	a, c = scrip("TA"), scrip("TC")
	entry(a, "2026-06-01", 10, 10)
	ca = action("Merger", c, "2026-06-02", [{"script": a, "new_shares": 2, "old_shares": 1, "share_ratio": "9:9"}])
	row = ca.scrip_rows[0]
	if row.share_ratio != "2 : 1":
		raise AssertionError(f"read-only ratio should follow New / Old Ratio: {row.share_ratio}")
	eq(bal(c).qty, 20, "2 new for every 1 old")


def test_demerger_into_three_new_scrips_old_ends():
	o, x, y, z = scrip("3O"), scrip("3X"), scrip("3Y"), scrip("3Z")
	entry(o, "2026-06-01", 70, 33.33)
	entry(o, "2026-06-02", 29, 41.17)
	before = bal(o).value
	ca = demerger(o, [(x, 50), (y, 30), (z, 20)], "2026-06-03")
	eq(bal(o).qty, 0, "old scrip ends")
	for s in (x, y, z):
		eq(bal(s).qty, 99, f"{s} same qty as the old holding")
	eq(bal(x).value + bal(y).value + bal(z).value, before, "cost divided exactly")
	eq(bal(x).value, flt(before * 0.5, 2), "X 50%", places=1)
	row = next(r for r in ca.demerger_rows if r.script == z)
	eq(row.new_rate, row.new_cost / row.new_qty, "rate shown on the row", places=4)
	if ca.scrip_rows:
		raise AssertionError("Merger table must be empty on a demerger")


def test_demerger_user_example_1_for_2_cost_80_20():
	# 150 A (100 for 40,000 and 50 for 23,000), 1 B for 2 A, 20% of the cost to B
	a, b = scrip("XA"), scrip("XB")
	l1 = entry(a, "2026-06-01", 100, 400)
	l2 = entry(a, "2026-06-02", 50, 460)
	ca = demerger(a, [(a, 1, 1, 80), (b, 1, 2, 20)], "2026-06-03")
	rows = {(r.old_entry, r.new_script): r for r in ca.conversions}
	eq(rows[(l1.name, a)].new_cost, 32000, "purchase 1, A cost after")
	eq(rows[(l2.name, a)].new_cost, 18400, "purchase 2, A cost after")
	eq(rows[(l1.name, b)].new_qty, 50, "purchase 1, B shares")
	eq(rows[(l1.name, b)].new_cost, 8000, "purchase 1, B cost")
	eq(rows[(l2.name, b)].new_qty, 25, "purchase 2, B shares")
	eq(rows[(l2.name, b)].new_cost, 4600, "purchase 2, B cost")
	eq(bal(a).qty, 150, "A still 150")
	eq(bal(a).value, 50400, "A cost")
	eq(bal(a).rate, 336, "A average falls from 420 to 336")
	eq(bal(b).qty, 75, "B 75 shares")
	eq(bal(b).value, 12600, "B cost")
	eq(bal(b).rate, 168, "B average 168")
	if ca.demerger_rows[1].share_ratio != "1 : 2":
		raise AssertionError(f"ratio shown: {ca.demerger_rows[1].share_ratio}")
