# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Script Entry: one purchase lot. Replaces the entry half of Investment Portfolio for the
new flow. Investment Portfolio itself is left unchanged.

On submit: entry JV (unless an existing JV is linked), ledger row, Script balance and
moving rate updated. Lot pending qty is reduced only by Script Exit (FIFO) and
Script Corporate Action (split).
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_link_to_form, getdate, nowdate

from portfolio.portfolio import script_ledger as sl

# Entries created by a Script Corporate Action, and the ledger type each one posts
CORPORATE_ENTRY_TYPES = {"Split": "Split In", "Merger": "Merger In", "Demerger": "Demerger In"}


class ScriptEntry(Document):
	def validate(self):
		if self.entry_type in CORPORATE_ENTRY_TYPES and not self.corporate_action:
			frappe.throw(_("{0} entries are created only by a Script Corporate Action.").format(_(self.entry_type)))
		if flt(self.qty) <= 0:
			frappe.throw(_("Qty must be greater than 0"))
		if flt(self.entry_price) <= 0:
			frappe.throw(_("Entry Price must be greater than 0"))

		self.currency = frappe.get_cached_value("Company", self.company, "default_currency")
		self.calculate_amounts()
		self.validate_existing_jv()

		if self.docstatus == 0:
			self.status = "Draft"
			self.bonus_qty = 0
			self.exited_qty = 0
			self.total_qty = flt(self.qty)
			self.pending_qty = flt(self.qty)

	def calculate_amounts(self):
		if self.entry_type in CORPORATE_ENTRY_TYPES:
			# Cost comes from the corporate action row so the carrying value is kept to the paisa
			self.entry_amount = flt(self.total_cost_of_ownership, 2)
			self.entry_charges = 0
			self.capitalise_charges = 0
			self.cost_amount = self.entry_amount
			return

		self.entry_amount = flt(flt(self.qty) * flt(self.entry_price), 2)

		if self.set_entry_charges_manually:
			self.total_cost_of_ownership = flt(self.entry_amount + flt(self.entry_charges), 2)
		else:
			if flt(self.total_cost_of_ownership) <= 0:
				self.total_cost_of_ownership = self.entry_amount
			self.entry_charges = flt(flt(self.total_cost_of_ownership) - self.entry_amount, 2)

		if flt(self.entry_charges) < 0:
			frappe.throw(_("Total Cost Of Ownership cannot be less than Entry Amount."))

		# G8 / decision D2: charges added to cost and moving rate (AS 13) or expensed (Ind AS FVTPL)
		self.capitalise_charges = 1 if sl.get_settings().capitalise_purchase_charges else 0
		self.cost_amount = self.total_cost_of_ownership if self.capitalise_charges else self.entry_amount

		if flt(self.entry_charges) and not self.capitalise_charges and not self.is_existing:
			if self.entry_type == "Purchase" and not self.investment_charges_account:
				frappe.throw(_("Investment Charges Account is required when there are entry charges."))

	def validate_existing_jv(self):
		if not self.jv_of_entry:
			return
		if not self.is_existing:
			self.jv_of_entry = None
			return
		used = frappe.get_all(
			"Script Entry",
			filters={"jv_of_entry": self.jv_of_entry, "name": ("!=", self.name), "docstatus": ("!=", 2)},
			pluck="name",
		)
		if used:
			frappe.throw(
				_("Journal Entry {0} is already used in Script Entry {1}.").format(
					frappe.bold(self.jv_of_entry), ", ".join(used)
				)
			)

	def before_submit(self):
		sl.lock_script(self.script)
		ttype = CORPORATE_ENTRY_TYPES.get(self.entry_type, "Purchase")
		sl.validate_posting_date(
			self.script, self.company, self.posting_date, ttype, ignore_voucher=self.corporate_action
		)
		if self.entry_type == "Purchase" and not self.is_existing and not self.funds_debited_from:
			frappe.throw(_("Bank Account is required to post the entry JV."))

	def on_submit(self):
		if self.entry_type == "Purchase" and not self.is_existing:
			self.make_entry_jv()

		sl.make_ledger_entry(
			self,
			CORPORATE_ENTRY_TYPES.get(self.entry_type, "Purchase"),
			qty_change=flt(self.qty),
			value_change=flt(self.cost_amount),
			posting_date=self.posting_date,
			txn_rate=flt(self.entry_price),
			txn_amount=flt(self.cost_amount),
		)
		self.update(sl.refresh_lot(self.name) or {})
		sl.update_script_balance(self.script)

	def make_entry_jv(self):
		if self.capitalise_charges:
			rows = [
				{"account": self.holding_account, "debit": self.total_cost_of_ownership},
				{"account": self.funds_debited_from, "credit": self.total_cost_of_ownership},
			]
		else:
			rows = [
				{"account": self.holding_account, "debit": self.entry_amount},
				{"account": self.investment_charges_account, "debit": self.entry_charges},
				{"account": self.funds_debited_from, "credit": self.total_cost_of_ownership},
			]
		jv = sl.make_journal_entry(self, self.posting_date, rows)
		self.db_set({"jv_of_entry": jv, "jv_auto_created": 1})
		frappe.msgprint(_("Journal Entry {0} created.").format(get_link_to_form("Journal Entry", jv)))

	def before_cancel(self):
		self.ignore_linked_doctypes = ("Script Ledger Entry", "Journal Entry")
		if self.corporate_action and not self.flags.from_corporate_action:
			frappe.throw(
				_("This lot was created by {0}. Cancel that corporate action instead.").format(
					get_link_to_form("Script Corporate Action", self.corporate_action)
				)
			)
		exits = frappe.db.sql(
			"""
			select distinct e.name from `tabScript Exit Lot` l join `tabScript Exit` e on e.name=l.parent
			where l.script_entry=%s and e.docstatus=1
			""",
			self.name,
		)
		if exits:
			frappe.throw(
				_("Cannot cancel. Qty from this lot was sold in {0}. Cancel those exits first.").format(
					", ".join(get_link_to_form("Script Exit", e[0]) for e in exits)
				)
			)
		actions = frappe.db.sql(
			"""
			select distinct a.name from `tabScript Corporate Action Lot` l
			join `tabScript Corporate Action` a on a.name=l.parent
			where l.script_entry=%s and a.docstatus=1
			""",
			self.name,
		)
		if actions:
			frappe.throw(
				_("Cannot cancel. This lot has a bonus or split in {0}. Cancel those first.").format(
					", ".join(get_link_to_form("Script Corporate Action", a[0]) for a in actions)
				)
			)
		sl.lock_script(self.script)

	def on_cancel(self):
		self.ignore_linked_doctypes = ("Script Ledger Entry", "Journal Entry")
		sl.cancel_ledger_entries(self)
		if self.jv_auto_created:
			sl.cancel_journal_entry(self.jv_of_entry)
		self.update(sl.refresh_lot(self.name) or {})
		sl.update_script_balance(self.script)


	def on_trash(self):
		sl.delete_cancelled_ledger(self)


@frappe.whitelist()
def get_lot_exits(script_entry):
	"""Read-only view of exits that used this lot (decision O4: no stored back-link)."""
	frappe.has_permission("Script Entry", "read", script_entry, throw=True)
	return frappe.db.sql(
		"""
		select e.name, e.exit_date, l.qty, l.pending_before, l.pending_after, e.cost_rate, e.exit_price
		from `tabScript Exit Lot` l join `tabScript Exit` e on e.name=l.parent
		where l.script_entry=%s and e.docstatus=1
		order by e.exit_date, e.creation
		""",
		script_entry,
		as_dict=True,
	)


def get_split_target(doc, posting_date=None):
	"""Qty and cost that a split of this lot moves: pending qty at the moving rate."""
	bal = sl.get_balance(doc.script, doc.company, posting_date)
	qty = flt(doc.pending_qty, 9)
	value = flt(bal.value, 2) if abs(qty - bal.qty) <= sl.QTY_TOLERANCE else flt(qty * bal.rate, 2)
	return frappe._dict(qty=qty, rate=bal.rate, value=value)


@frappe.whitelist()
def get_split_summary(name, split_date=None):
	"""Required split amount for the Portfolio Split summary on the form."""
	doc = frappe.get_doc("Script Entry", name)
	doc.check_permission("read")
	if doc.is_split and doc.split_action:
		# After the split the pending qty is 0, so show what the split record moved
		action = frappe.db.get_value(
			"Script Corporate Action",
			doc.split_action,
			["split_qty", "moving_rate", "split_value"],
			as_dict=True,
		)
		if action:
			return frappe._dict(
				qty=action.split_qty, rate=action.moving_rate, value=action.split_value, is_split=1
			)
	return get_split_target(doc, split_date or nowdate())


@frappe.whitelist()
def process_split(name):
	"""Split button on Script Entry, same rules as Investment Portfolio.

	The pending qty of this lot leaves at the moving rate and a new Script Entry is created
	for each row. A Script Corporate Action (Split) is created and submitted automatically
	as the record, so cancelling that record undoes the split.
	"""
	doc = frappe.get_doc("Script Entry", name)
	doc.check_permission("submit")

	if doc.docstatus != 1:
		frappe.throw(_("Document must be submitted before Split"))
	if doc.is_split or doc.status not in ("Holding", "Partially Exited") or flt(doc.pending_qty) <= 0:
		frappe.throw(_("Split can only be done when status is Holding or Partially Exited"))
	if not doc.split_rows:
		frappe.throw(_("Add at least one row in Script Entry Split table"))
	split_date = doc.split_date or nowdate()
	if getdate(split_date) < getdate(doc.posting_date):
		frappe.throw(_("Split Date cannot be before the Posting Date of this entry."))

	# Qty is whatever the user enters per row: it is not matched with Qty After Split.
	# Only the cost must add up, which Script Corporate Action checks.
	split_value = None
	for row in doc.split_rows:
		if flt(row.percentage) > 0:
			if split_value is None:
				split_value = get_split_target(doc, split_date).value
			row.amount = flt(flt(split_value) * flt(row.percentage) / 100, 2)
			if flt(row.qty) > 0:
				row.rate = flt(flt(row.amount) / flt(row.qty), 4)
		if not row.script or flt(row.qty) <= 0 or (flt(row.rate) <= 0 and flt(row.amount) <= 0):
			frappe.throw(
				_("Row {0}: Script, Qty and Percentage / Per Share Price / Amount are mandatory").format(row.idx)
			)

	action = frappe.get_doc(
		{
			"doctype": "Script Corporate Action",
			"action_type": "Split",
			"company": doc.company,
			"script": doc.script,
			"source_entry": doc.name,
			"posting_date": split_date,
			"remarks": _("Split from Script Entry {0}").format(doc.name),
			"split_rows": [
				{"script": r.script, "percentage": r.percentage, "qty": r.qty, "rate": r.rate, "amount": r.amount}
				for r in doc.split_rows
			],
		}
	)
	action.flags.ignore_permissions = True
	action.flags.from_script_entry = True
	action.insert()
	action.submit()

	new_entries = []
	for row, action_row in zip(doc.split_rows, action.split_rows):
		frappe.db.set_value(
			"Script Corporate Action Split",
			row.name,
			{"script_entry": action_row.script_entry, "rate": action_row.rate, "amount": action_row.amount},
		)
		new_entries.append(action_row.script_entry)
	doc.db_set({"is_split": 1, "split_action": action.name, "split_date": split_date})
	return new_entries


@frappe.whitelist()
def get_bonus_holding(script, company, posting_date=None):
	"""Holding qty for the Apply Bonus dialog."""
	frappe.has_permission("Script Entry", "read", throw=True)
	return sl.get_balance(script, company, posting_date or nowdate())


@frappe.whitelist()
def apply_bonus(script, company, ratio, posting_date):
	"""Apply Bonus dialog on the Script Entry list, same as Investment Portfolio.

	Every open lot of the script gets pending qty x ratio more shares. The record is a
	Script Corporate Action (Bonus), created and submitted automatically.
	"""
	frappe.has_permission("Script Entry", "submit", throw=True)
	action = frappe.get_doc(
		{
			"doctype": "Script Corporate Action",
			"action_type": "Bonus",
			"company": company,
			"script": script,
			"ratio": flt(ratio),
			"posting_date": posting_date,
		}
	)
	action.flags.ignore_permissions = True
	action.insert()
	action.submit()
	return {"name": action.name, "total_qty_change": action.total_qty_change, "lots": len(action.lots)}
