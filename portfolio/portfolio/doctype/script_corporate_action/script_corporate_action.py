# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Script Corporate Action: bonus and split for the Script Entry / Exit flow.
Investment Corporate Action (old flow, Investment Portfolio) is left unchanged.

Bonus: each open lot gets pending x ratio more qty. Total cost unchanged, so the
moving rate falls.
Split: the pending qty of one lot (source_entry, set by the Split button on Script
Entry) or, when empty, the whole holding of the script moves to the split rows (same
script for a face-value split, new scripts for a demerger). The qty leaves at the
moving rate, and the total cost of the rows must equal that cost, so carrying value
is kept and the moving rate of any remaining lots does not change.
Merger: many old scrips (the rows) into one new scrip (the Script field), each with a
ratio. Demerger: one old scrip (the Script field) into the scrips of the rows, each with
a qty ratio and a cost %. Each old lot keeps its own cost. The whole unsold holding on the record date (Posting Date) moves. Merger makes
one new Script Entry for the whole action; Demerger makes one for each old lot and new
scrip. No Journal Entry: cost stays in the same ledger account. Calculation is in
corporate_action_calc.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, get_link_to_form

from portfolio.portfolio import corporate_action_calc as calc
from portfolio.portfolio import script_ledger as sl

CONVERSION_TYPES = ("Merger", "Demerger")


class ScriptCorporateAction(Document):
	def validate(self):
		if self.action_type in CONVERSION_TYPES:
			return self.validate_conversion()
		self.set("scrip_rows", [])
		self.set("demerger_rows", [])
		self.set("conversions", [])

		bal = sl.get_balance(self.script, self.company, self.posting_date)
		self.balance_qty = bal.qty
		self.moving_rate = bal.rate
		self.balance_value = bal.value
		if bal.qty <= 0:
			frappe.throw(
				_("Script {0} has no holding in {1} on this date.").format(
					frappe.bold(self.script), frappe.bold(self.company)
				)
			)

		if self.action_type == "Bonus":
			self.set("split_rows", [])
			if flt(self.ratio) <= 0:
				frappe.throw(_("Bonus Ratio must be greater than 0"))
			self.total_qty_change = flt(bal.qty * flt(self.ratio), 9)
		else:
			self.ratio = 0
			self.set_split_source(bal)
			self.validate_split_rows()

		if self.docstatus == 0:
			self.set_lots(self.filter_lots(sl.get_open_lots(self.script, self.company, self.posting_date)))

	def set_split_source(self, bal):
		"""Qty and cost that leave the script. One lot at the moving rate, or the whole holding."""
		if not self.source_entry:
			self.split_qty = bal.qty
			self.split_value = flt(bal.value, 2)
			return
		lot = frappe.db.get_value(
			"Script Entry", self.source_entry, ["script", "company", "docstatus", "pending_qty"], as_dict=True
		)
		if not lot or lot.docstatus != 1 or lot.script != self.script or lot.company != self.company:
			frappe.throw(_("Split From Lot must be a submitted Script Entry of this script and company."))
		if flt(lot.pending_qty) <= 0:
			frappe.throw(_("Script Entry {0} has no pending qty to split.").format(frappe.bold(self.source_entry)))
		self.split_qty = flt(lot.pending_qty, 9)
		if abs(self.split_qty - bal.qty) <= sl.QTY_TOLERANCE:
			self.split_value = flt(bal.value, 2)
		else:
			self.split_value = flt(self.split_qty * bal.rate, 2)

	def filter_lots(self, lots):
		if self.action_type == "Split" and self.source_entry:
			return [l for l in lots if l.name == self.source_entry]
		return lots

	def validate_split_rows(self):
		if not self.split_rows:
			frappe.throw(_("Add at least one row in Split Into."))
		total_qty = total_amount = 0
		for row in self.split_rows:
			if flt(row.qty) <= 0:
				frappe.throw(_("Row {0}: Qty must be greater than 0").format(row.idx))
			if flt(row.amount) <= 0 and flt(row.rate) > 0:
				row.amount = flt(flt(row.qty) * flt(row.rate), 2)
			if flt(row.amount) <= 0:
				frappe.throw(_("Row {0}: enter Rate or Cost Amount").format(row.idx))
			row.rate = flt(flt(row.amount) / flt(row.qty), 9)
			total_qty += flt(row.qty)
			total_amount += flt(row.amount)

		diff = flt(flt(self.split_value) - total_amount, 2)
		if abs(diff) > 0.01:
			frappe.throw(
				_(
					"Total split amount {0} must equal the cost being split {1} ({2} qty at moving rate {3}). Difference {4}."
				).format(
					flt(total_amount, 2),
					flt(self.split_value, 2),
					flt(self.split_qty, 4),
					flt(self.moving_rate, 4),
					diff,
				),
				title=_("Carrying Value Not Kept"),
			)
		if diff:
			last = self.split_rows[-1]
			last.amount = flt(flt(last.amount) + diff, 2)
			last.rate = flt(flt(last.amount) / flt(last.qty), 9)
		self.total_qty_change = flt(total_qty, 9)

	def set_lots(self, lots):
		self.set("lots", [])
		for lot in lots:
			change = (
				flt(flt(lot.pending_qty) * flt(self.ratio), 9)
				if self.action_type == "Bonus"
				else -flt(lot.pending_qty, 9)
			)
			self.append(
				"lots",
				{
					"script_entry": lot.name,
					"pending_before": flt(lot.pending_qty, 9),
					"qty_change": change,
					"pending_after": flt(flt(lot.pending_qty) + change, 9),
				},
			)
		return lots

	def before_submit(self):
		if self.action_type in CONVERSION_TYPES:
			return self.before_submit_conversion()
		scripts = {self.script} | {r.script for r in self.split_rows}
		for script in sorted(scripts):
			sl.lock_script(script)

		ttype = "Bonus" if self.action_type == "Bonus" else "Split Out"
		sl.validate_posting_date(self.script, self.company, self.posting_date, ttype)

		bal = sl.get_balance(self.script, self.company, self.posting_date)
		all_lots = sl.get_open_lots(self.script, self.company, self.posting_date, for_update=True)
		lot_qty = sum(flt(l.pending_qty) for l in all_lots)
		if abs(lot_qty - bal.qty) > 0.0001:
			frappe.throw(
				_("Open lots ({0}) do not match the script balance ({1}). Run Rebuild Balance on the Script.").format(
					lot_qty, bal.qty
				)
			)
		lots = self.set_lots(self.filter_lots(all_lots))

		if self.action_type == "Bonus":
			self.total_qty_change = flt(sum(flt(r.qty_change) for r in self.lots), 9)
		else:
			accounts = {l.holding_account for l in lots}
			if len(accounts) > 1:
				frappe.throw(_("Lots of this script use more than one Capital Account. Split cannot pick one."))
			self.set_split_source(bal)
			self.validate_split_rows()

	def on_submit(self):
		if self.action_type in CONVERSION_TYPES:
			return self.on_submit_conversion()
		bal = sl.get_balance(self.script, self.company, self.posting_date)
		if self.action_type == "Bonus":
			sl.make_ledger_entry(
				self, "Bonus", qty_change=self.total_qty_change, value_change=0, posting_date=self.posting_date
			)
			self.refresh_lots()
			sl.update_script_balance(self.script)
			return

		sl.make_ledger_entry(
			self,
			"Split Out",
			qty_change=-flt(self.split_qty),
			value_change=-flt(self.split_value),
			posting_date=self.posting_date,
			txn_rate=bal.rate,
			txn_amount=self.split_value,
		)
		self.refresh_lots()
		self.create_split_entries()
		for script in {self.script} | {r.script for r in self.split_rows}:
			sl.update_script_balance(script)

	def create_split_entries(self):
		first_lot = frappe.db.get_value(
			"Script Entry",
			self.lots[0].script_entry,
			["segment", "category", "holding_account", "funds_debited_from", "investment_charges_account"],
			as_dict=True,
		)
		for row in self.split_rows:
			entry = frappe.get_doc(
				{
					"doctype": "Script Entry",
					"entry_type": "Split",
					"corporate_action": self.name,
					"split_from": self.source_entry,
					"company": self.company,
					"script": row.script,
					"segment": first_lot.segment,
					"category": first_lot.category,
					"posting_date": self.posting_date,
					"qty": row.qty,
					"entry_price": row.rate,
					"total_cost_of_ownership": row.amount,
					"is_existing": 1,
					"holding_account": first_lot.holding_account,
					"funds_debited_from": first_lot.funds_debited_from,
					"investment_charges_account": first_lot.investment_charges_account,
				}
			)
			entry.flags.ignore_permissions = True
			entry.flags.from_corporate_action = True
			entry.insert()
			entry.submit()
			frappe.db.set_value("Script Corporate Action Split", row.name, "script_entry", entry.name)
			row.script_entry = entry.name
			if not self.flags.from_script_entry:
				frappe.msgprint(_("Script Entry {0} created.").format(get_link_to_form("Script Entry", entry.name)))

	def refresh_lots(self):
		for row in self.lots:
			sl.refresh_lot(row.script_entry)

	def before_cancel(self):
		self.ignore_linked_doctypes = ("Script Ledger Entry", "Script Entry")
		if self.action_type in CONVERSION_TYPES:
			check_conversion_user()
			for script in sorted(self.get_conversion_scrips()):
				sl.lock_script(script)
			self.check_new_entries_not_sold()
			return
		for script in sorted({self.script} | {r.script for r in self.split_rows}):
			sl.lock_script(script)

	def on_cancel(self):
		self.ignore_linked_doctypes = ("Script Ledger Entry", "Script Entry")
		if self.action_type in CONVERSION_TYPES:
			return self.on_cancel_conversion()
		if self.action_type == "Split":
			self.unlink_source_split_rows()
			for row in reversed(self.split_rows):
				if row.script_entry and frappe.db.get_value("Script Entry", row.script_entry, "docstatus") == 1:
					entry = frappe.get_doc("Script Entry", row.script_entry)
					entry.flags.ignore_permissions = True
					entry.flags.from_corporate_action = True
					entry.cancel()
		sl.cancel_ledger_entries(self)
		self.refresh_lots()
		if self.source_entry:
			# Undo the Split button state so the lot can be split again
			frappe.db.set_value(
				"Script Entry", self.source_entry, {"is_split": 0, "split_action": None}, update_modified=False
			)
		for script in {self.script} | {r.script for r in self.split_rows}:
			sl.update_script_balance(script)

	def unlink_source_split_rows(self):
		"""The Split button on Script Entry copies the new lots into the source lot's own
		split table. That submitted lot then links to them and Frappe blocks their cancel.
		Clear those links first (as Investment Portfolio cancellation did with split_from)."""
		if not self.source_entry:
			return
		new_entries = [r.script_entry for r in self.split_rows if r.script_entry]
		if not new_entries:
			return
		frappe.db.sql(
			"""
			update `tabScript Corporate Action Split` set script_entry=null
			where parenttype='Script Entry' and parent=%s and script_entry in %s
			""",
			(self.source_entry, tuple(new_entries)),
		)

	def on_trash(self):
		sl.delete_cancelled_ledger(self)

	# ------------------------------------------------------------ merger and demerger

	def get_rows(self):
		"""Merger: Old Scrips table. Demerger: Resulting Scrips table."""
		return self.scrip_rows if self.action_type == "Merger" else self.demerger_rows

	def get_old_scrips(self):
		if self.action_type == "Merger":
			return [r.script for r in self.scrip_rows]
		return [self.script]

	def get_conversion_scrips(self):
		return {self.script} | {r.script for r in self.get_rows()}

	def get_targets(self, old_scrip):
		"""New scrips that one old scrip converts into, with ratios."""
		if self.action_type == "Merger":
			row = next(r for r in self.scrip_rows if r.script == old_scrip)
			return [{"script": self.script, "new_shares": row.new_shares, "old_shares": row.old_shares, "cost_percent": 100}]
		return [
			{"script": r.script, "new_shares": r.new_shares, "old_shares": r.old_shares, "cost_percent": r.cost_percent}
			for r in self.demerger_rows
		]

	def validate_conversion(self):
		self.ratio = 0
		self.source_entry = None
		self.set("split_rows", [])
		self.set("demerger_rows" if self.action_type == "Merger" else "scrip_rows", [])
		self.validate_scrip_rows()
		self.set_conversion()

	def validate_scrip_rows(self):
		if not self.get_rows():
			frappe.throw(
				_("Add the old scrips in the Old Scrips table.")
				if self.action_type == "Merger"
				else _("Add the resulting scrips in the Resulting Scrips table.")
			)
		seen = set()
		for row in self.get_rows():
			set_share_ratio(row)
			if flt(row.new_shares) <= 0 or flt(row.old_shares) <= 0:
				frappe.throw(_("Row {0}: New Ratio and Old Ratio must be greater than 0.").format(row.idx))
			if row.script in seen:
				frappe.throw(_("Row {0}: Scrip {1} is added twice.").format(row.idx, frappe.bold(row.script)))
			seen.add(row.script)

		if self.action_type == "Merger":
			if self.script in seen:
				frappe.throw(
					_("Scrip {0} is the new scrip, so it cannot also be an old scrip.").format(frappe.bold(self.script))
				)
		else:
			if any(flt(r.cost_percent) <= 0 for r in self.demerger_rows):
				frappe.throw(_("Enter a Cost % above 0 for every resulting scrip."))
			total = sum(flt(r.cost_percent) for r in self.demerger_rows)
			if abs(total - 100) > 0.0001:
				frappe.throw(
					_("Cost % of the scrips must total 100. It is {0} now.").format(flt(total, 4)),
					title=_("Cost % Not 100"),
				)

		duplicate = frappe.db.exists(
			"Script Corporate Action",
			{
				"action_type": self.action_type,
				"company": self.company,
				"script": self.script,
				"posting_date": self.posting_date,
				"docstatus": 1,
				"name": ("!=", self.name or ""),
			},
		)
		if duplicate:
			frappe.throw(
				_("{0} {1} already records this {2} for the same scrip and date.").format(
					_("Script Corporate Action"), get_link_to_form("Script Corporate Action", duplicate), _(self.action_type)
				)
			)

	def check_after_record_date(self, script, what):
		"""Nothing may be posted after the record date: the qty held on it must be what moves."""
		later = frappe.db.sql(
			"""
			select transaction_type, voucher_type, voucher_no, posting_date from `tabScript Ledger Entry`
			where script=%s and company=%s and is_cancelled=0 and posting_date > %s
			order by posting_date limit 1
			""",
			(script, self.company, self.posting_date),
			as_dict=True,
		)
		if later:
			l = later[0]
			frappe.throw(
				_(
					"{0} {1} has a {2} ({3}) on {4}, after the record date {5}. Cancel it first, or use a later record date."
				).format(
					what,
					frappe.bold(script),
					_(l.transaction_type),
					get_link_to_form(l.voucher_type, l.voucher_no),
					formatdate(l.posting_date),
					formatdate(self.posting_date),
				),
				title=_("Transaction After Record Date"),
			)

	def get_conversion_groups(self, for_update=False):
		"""Holding and open lots of each old scrip on the record date."""
		old_scrips = self.get_old_scrips()
		for script in old_scrips:
			self.check_after_record_date(script, _("Old scrip"))
		for script in self.get_conversion_scrips() - set(old_scrips):
			self.check_after_record_date(script, _("New scrip"))

		groups, accounts = [], set()
		for script in old_scrips:
			bal = sl.get_balance(script, self.company, self.posting_date)
			if bal.qty <= 0:
				frappe.throw(
					_("Scrip {0} has no unsold qty in {1} on the record date {2}.").format(
						frappe.bold(script), frappe.bold(self.company), formatdate(self.posting_date)
					)
				)
			lots = sl.get_open_lots(script, self.company, self.posting_date, for_update=for_update)
			lot_qty = sum(flt(l.pending_qty) for l in lots)
			if abs(lot_qty - bal.qty) > 0.0001:
				frappe.throw(
					_("Open lots of {0} ({1}) do not match its balance ({2}). Run Rebuild Balance on the Script.").format(
						frappe.bold(script), lot_qty, bal.qty
					)
				)
			accounts |= {l.holding_account for l in lots}
			groups.append(frappe._dict(script=script, bal=bal, lots=lots, targets=self.get_targets(script)))

		if len(accounts) > 1:
			frappe.throw(
				_("The lots use more than one Capital Account ({0}). A {1} must use one account.").format(
					", ".join(sorted(a or _("blank") for a in accounts)), _(self.action_type)
				)
			)
		return groups

	def set_conversion(self, for_update=False):
		"""Fill the preview: lots, old entry to new entry rows and scrip totals."""
		groups = self.get_conversion_groups(for_update=for_update)
		self.set("lots", [])
		self.set("conversions", [])
		totals = {}
		for group in groups:
			for lot in group.lots:
				# Own cost of the unsold part of the lot, so each purchase keeps what it cost
				e = frappe.db.get_value("Script Entry", lot.name, ["cost_amount", "total_qty"], as_dict=True)
				lot.own_cost = flt(e.cost_amount) * flt(lot.pending_qty) / flt(e.total_qty) if flt(e.total_qty) else 0
			result = calc.convert_group(group.lots, group.bal.value, group.targets)
			for lot, res in zip(group.lots, result["lots"]):
				self.append(
					"lots",
					{
						"script_entry": lot.name,
						"pending_before": flt(lot.pending_qty, 9),
						"qty_change": -flt(lot.pending_qty, 9),
						"pending_after": 0,
					},
				)
				original_date = frappe.db.get_value("Script Entry", lot.name, "original_purchase_date")
				for row in res["rows"]:
					self.append(
						"conversions",
						{
							"old_script": group.script,
							"old_entry": lot.name,
							"original_purchase_date": original_date or lot.posting_date,
							"old_qty": res["pending_qty"],
							"old_cost": res["cost"],
							"new_script": row["script"],
							"entitlement": row["entitlement"],
							"new_qty": row["new_qty"],
							"new_cost": row["new_cost"],
							"new_rate": row["new_rate"],
						},
					)
			# Merger: totals are per old scrip row. Demerger: per resulting scrip row.
			for t in result["targets"]:
				totals[group.script if self.action_type == "Merger" else t["script"]] = t

		for row in self.get_rows():
			t = totals[row.script]
			row.entitlement = t["entitlement"]
			row.new_qty = t["new_qty"]
			row.dropped_fraction = t["dropped_fraction"]
			row.new_cost = t["new_cost"]
			if self.action_type == "Merger":
				row.holding_qty = t["holding_qty"]
			else:
				row.new_rate = flt(t["new_cost"] / t["new_qty"], 9) if t["new_qty"] else 0
			if t["new_qty"] < 1:
				frappe.throw(
					_("Row {0}: the holding gives less than one whole share of the new scrip ({1}).").format(
						row.idx, flt(t["entitlement"], 4)
					),
					title=_("Less Than One Share"),
				)

		self.balance_qty = flt(sum(g.bal.qty for g in groups), 9)
		self.balance_value = flt(sum(g.bal.value for g in groups), 2)
		self.moving_rate = flt(self.balance_value / self.balance_qty, 9) if self.balance_qty else 0
		self.total_cost_before = self.balance_value
		self.total_cost_after = flt(sum(flt(r.new_cost) for r in self.conversions), 2)
		self.total_qty_change = flt(sum(flt(r.new_qty) for r in self.conversions), 9)
		if abs(self.total_cost_before - self.total_cost_after) > 0.001:
			frappe.throw(
				_("Total cost after ({0}) does not equal total cost before ({1}).").format(
					self.total_cost_after, self.total_cost_before
				)
			)
		return groups

	def before_submit_conversion(self):
		check_conversion_user()
		for script in sorted(self.get_conversion_scrips()):
			sl.lock_script(script)
		for script in self.get_old_scrips():
			sl.validate_posting_date(script, self.company, self.posting_date, f"{self.action_type} Out")
		# Recalculate under lock, so the preview cannot be stale
		self.validate_scrip_rows()
		self.set_conversion(for_update=True)

	def on_submit_conversion(self):
		for script in self.get_old_scrips():
			bal = sl.get_balance(script, self.company, self.posting_date)
			sl.make_ledger_entry(
				self,
				f"{self.action_type} Out",
				script=script,
				qty_change=-flt(bal.qty),
				value_change=-flt(bal.value),
				posting_date=self.posting_date,
				txn_rate=bal.rate,
				txn_amount=bal.value,
			)
		self.refresh_lots()

		for spec in self.get_new_entry_specs():
			old = frappe.db.get_value(
				"Script Entry",
				spec.copy_from,
				["segment", "category", "holding_account", "funds_debited_from", "investment_charges_account"],
				as_dict=True,
			)
			entry = frappe.get_doc(
				{
					"doctype": "Script Entry",
					"entry_type": self.action_type,
					"corporate_action": self.name,
					"converted_from": spec.converted_from,
					"original_purchase_date": spec.original_purchase_date,
					"company": self.company,
					"script": spec.script,
					"segment": old.segment,
					"category": old.category,
					"posting_date": self.posting_date,
					"qty": spec.qty,
					"entry_price": flt(spec.cost / spec.qty, 9),
					"total_cost_of_ownership": spec.cost,
					"is_existing": 1,
					"holding_account": old.holding_account,
					"funds_debited_from": old.funds_debited_from,
					"investment_charges_account": old.investment_charges_account,
				}
			)
			entry.flags.ignore_permissions = True
			entry.flags.from_corporate_action = True
			entry.insert()
			entry.submit()
			for row in spec.rows:
				row.db_set("new_entry", entry.name)

		for script in self.get_conversion_scrips():
			sl.update_script_balance(script)
		frappe.msgprint(
			_("{0} new Script Entries created.").format(len({r.new_entry for r in self.conversions if r.new_entry})),
			alert=True,
		)

	def get_new_entry_specs(self):
		"""Merger: one entry of the new scrip for the whole action. Demerger: one entry per
		old lot and resulting scrip. The conversion rows of each entry get its name."""
		rows = [r for r in self.conversions if flt(r.new_qty) > 0]
		if self.action_type == "Merger":
			return [
				frappe._dict(
					script=self.script,
					qty=flt(sum(flt(r.new_qty) for r in rows), 9),
					cost=flt(sum(flt(r.new_cost) for r in rows), 2),
					converted_from=None,
					original_purchase_date=min(r.original_purchase_date for r in rows),
					copy_from=rows[0].old_entry,
					rows=self.conversions,
				)
			]
		return [
			frappe._dict(
				script=r.new_script,
				qty=flt(r.new_qty),
				cost=flt(r.new_cost),
				converted_from=r.old_entry,
				original_purchase_date=r.original_purchase_date,
				copy_from=r.old_entry,
				rows=[r],
			)
			for r in rows
		]

	def check_new_entries_not_sold(self):
		new_entries = [r.new_entry for r in self.conversions if r.new_entry]
		if not new_entries:
			return
		sold = frappe.db.sql(
			"""
			select l.script_entry, e.name from `tabScript Exit Lot` l join `tabScript Exit` e on e.name = l.parent
			where l.script_entry in %s and e.docstatus = 1
			order by e.exit_date, e.creation limit 1
			""",
			(tuple(new_entries),),
		)
		if sold:
			frappe.throw(
				_("Cannot cancel. New entry {0} is already sold in {1}. Cancel that sale first.").format(
					get_link_to_form("Script Entry", sold[0][0]), get_link_to_form("Script Exit", sold[0][1])
				),
				title=_("New Entry Sold"),
			)

	def on_cancel_conversion(self):
		# New lots first, latest first. Script Entry blocks this if a new lot is sold or has a later action.
		for row in reversed(self.conversions):
			if row.new_entry and frappe.db.get_value("Script Entry", row.new_entry, "docstatus") == 1:
				entry = frappe.get_doc("Script Entry", row.new_entry)
				entry.flags.ignore_permissions = True
				entry.flags.from_corporate_action = True
				entry.cancel()
		sl.cancel_ledger_entries(self)
		self.refresh_lots()
		for script in self.get_conversion_scrips():
			sl.update_script_balance(script)


def set_share_ratio(row):
	"""Read-only Ratio (New : Old) shown from New Ratio and Old Ratio, for example 2 : 1."""
	row.share_ratio = f"{flt(row.new_shares):g} : {flt(row.old_shares):g}"


def can_manage_conversion(user=None):
	"""Portfolio Settings > Allowed Users. An empty list allows everyone with access."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	users = [r.user for r in sl.get_settings().get("corporate_action_users") or []]
	return not users or user in users


def check_conversion_user():
	if not can_manage_conversion():
		frappe.throw(
			_("Only the Allowed Users in Portfolio Settings can submit or cancel a Merger or Demerger."),
			frappe.PermissionError,
		)


def extend_bootinfo(bootinfo):
	bootinfo.portfolio_can_convert = can_manage_conversion()
