# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Script Exit: a sale of a script, independent of any one purchase lot.

- Qty can be anything up to the script balance on the exit date (G2, G3).
- Cost = exit qty x moving rate of the script and company on the exit date (G1).
- Lots are reduced FIFO, oldest first, partial from the next. The system fills the
  lots table, the user does not pick lots.
- Cost rate, cost amount and profit or loss are stored on the document (G4).
- One account for profit or loss on sale.
- Exit charges: deducted from proceeds, or booked to the Investment Charges Account (Portfolio Settings).
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, get_link_to_form, getdate

from portfolio.portfolio import script_ledger as sl


class ScriptExit(Document):
	def validate(self):
		if flt(self.exit_qty) <= 0:
			frappe.throw(_("Exit Qty must be greater than 0"))
		if flt(self.exit_price) <= 0:
			frappe.throw(_("Exit Price must be greater than 0"))

		self.currency = frappe.get_cached_value("Company", self.company, "default_currency")
		self.set_default_accounts()
		self.calculate_amounts()
		self.validate_exit_date()
		self.set_preview()

	def set_default_accounts(self):
		company = frappe.get_cached_value(
			"Company",
			self.company,
			["bank_account", "capital_account", "investment_charges_account", "investment_income_account"],
			as_dict=True,
		) or {}
		if not self.bank_account:
			self.bank_account = company.get("bank_account")
		if not self.investment_charges_account:
			self.investment_charges_account = company.get("investment_charges_account")
		if not self.profit_account:
			self.profit_account = company.get("investment_income_account")
		if not self.holding_account:
			lots = sl.get_open_lots(self.script, self.company, self.exit_date)
			self.holding_account = lots[0].holding_account if lots else company.get("capital_account")

	def calculate_amounts(self):
		self.exit_amount = flt(flt(self.exit_qty) * flt(self.exit_price), 2)
		if not self.set_charges:
			self.exit_charges = 0
		self.net_exit_amount = flt(self.exit_amount - flt(self.exit_charges), 2)
		if self.net_exit_amount < 0:
			frappe.throw(_("Exit Charges cannot be more than Exit Amount."))

	def validate_exit_date(self):
		"""G7: a sale cannot be dated before the first purchase of the script."""
		first = sl.get_first_purchase_date(self.script, self.company)
		if not first:
			frappe.throw(
				_("No submitted Script Entry found for Script {0} in {1}.").format(
					frappe.bold(self.script), frappe.bold(self.company)
				)
			)
		if getdate(self.exit_date) < getdate(first):
			frappe.throw(
				_("Exit Date {0} cannot be before the first purchase date {1} of Script {2}.").format(
					formatdate(self.exit_date), formatdate(first), frappe.bold(self.script)
				)
			)

	def set_preview(self):
		"""Show balance, rate and the FIFO lots before submit. Final values are set in before_submit."""
		bal = sl.get_balance(self.script, self.company, self.exit_date)
		self.available_qty = bal.qty
		self.moving_rate_preview = bal.rate
		self.validate_qty(bal)
		if self.docstatus == 0:
			self.set_lots(sl.allocate_fifo(self.script, self.company, self.exit_qty, self.exit_date))

	def validate_qty(self, bal):
		"""G3: exit qty cannot be more than the script holding on the exit date."""
		if flt(self.exit_qty) > flt(bal.qty) + sl.QTY_TOLERANCE:
			frappe.throw(
				_("Exit Qty {0} is more than the balance {1} of Script {2} in {3} on {4}.").format(
					flt(self.exit_qty, 4),
					flt(bal.qty, 4),
					frappe.bold(self.script),
					frappe.bold(self.company),
					formatdate(self.exit_date),
				),
				title=_("Not Enough Holding"),
			)

	def set_lots(self, allocation):
		self.set("lots", [])
		for row in allocation:
			self.append(
				"lots",
				{
					"script_entry": row.script_entry,
					"entry_date": row.entry_date,
					"entry_rate": row.entry_rate,
					"pending_before": row.pending_before,
					"qty": row.qty,
					"pending_after": row.pending_after,
				},
			)
		return allocation

	def before_submit(self):
		sl.lock_script(self.script)
		sl.validate_posting_date(self.script, self.company, self.exit_date, "Sale")

		bal = sl.get_balance(self.script, self.company, self.exit_date)
		self.validate_qty(bal)

		allocation = self.set_lots(
			sl.allocate_fifo(self.script, self.company, self.exit_qty, self.exit_date, for_update=True)
		)
		other_accounts = {r.holding_account for r in allocation if r.holding_account != self.holding_account}
		if other_accounts:
			frappe.throw(
				_("The lots used carry Capital Account {0}, not {1}. One exit must use lots of one account.").format(
					", ".join(frappe.bold(a or _("blank")) for a in other_accounts), frappe.bold(self.holding_account)
				)
			)

		self.cost_rate = bal.rate
		if abs(flt(self.exit_qty) - flt(bal.qty)) <= sl.QTY_TOLERANCE:
			# Full exit: take the whole remaining value so no rounding residue is left behind
			self.cost_amount = flt(bal.value, 2)
		else:
			self.cost_amount = flt(flt(self.exit_qty) * flt(bal.rate), 2)

		# G8: sale charges reduce proceeds, or are booked to the Investment Charges Account
		self.charges_in_proceeds = 1 if sl.get_settings().deduct_sale_charges_from_proceeds else 0
		proceeds = self.net_exit_amount if self.charges_in_proceeds else self.exit_amount
		self.profit_loss = flt(flt(proceeds) - flt(self.cost_amount), 2)

		if flt(self.exit_charges) and not self.charges_in_proceeds:
			if not self.investment_charges_account:
				frappe.throw(_("Investment Charges Account is required when there are exit charges."))

	def on_submit(self):
		self.make_exit_jv()
		proceeds = self.net_exit_amount if self.charges_in_proceeds else self.exit_amount
		sl.make_ledger_entry(
			self,
			"Sale",
			qty_change=-flt(self.exit_qty),
			value_change=-flt(self.cost_amount),
			posting_date=self.exit_date,
			txn_rate=flt(self.exit_price),
			txn_amount=flt(proceeds),
			profit_loss=flt(self.profit_loss),
		)
		for row in self.lots:
			sl.refresh_lot(row.script_entry)
		sl.update_script_balance(self.script)

	def make_exit_jv(self):
		rows = [
			{"account": self.bank_account, "debit": self.net_exit_amount},
			{"account": self.holding_account, "credit": self.cost_amount},
		]
		if not self.charges_in_proceeds:
			rows.append({"account": self.investment_charges_account, "debit": self.exit_charges})
		if self.profit_loss > 0:
			rows.append({"account": self.profit_account, "credit": self.profit_loss})
		elif self.profit_loss < 0:
			rows.append({"account": self.profit_account, "debit": abs(self.profit_loss)})

		jv = sl.make_journal_entry(self, self.exit_date, rows)
		self.db_set("jv_of_exit", jv)
		frappe.msgprint(_("Journal Entry {0} created.").format(get_link_to_form("Journal Entry", jv)))

	def before_cancel(self):
		self.ignore_linked_doctypes = ("Script Ledger Entry", "Journal Entry")
		sl.lock_script(self.script)

	def on_cancel(self):
		self.ignore_linked_doctypes = ("Script Ledger Entry", "Journal Entry")
		sl.cancel_ledger_entries(self)
		sl.cancel_journal_entry(self.jv_of_exit)
		for row in self.lots:
			sl.refresh_lot(row.script_entry)
		sl.update_script_balance(self.script)


	def on_trash(self):
		sl.delete_cancelled_ledger(self)


@frappe.whitelist()
def get_exit_preview(script, company, exit_date, exit_qty=0):
	"""Balance, moving rate and FIFO lots for the form, before saving."""
	frappe.has_permission("Script Exit", "create", throw=True)
	bal = sl.get_balance(script, company, exit_date)
	lots = []
	if flt(exit_qty) > 0 and flt(exit_qty) <= bal.qty + sl.QTY_TOLERANCE:
		lots = sl.allocate_fifo(script, company, exit_qty, exit_date)
	return {"available_qty": bal.qty, "moving_rate": bal.rate, "holding_value": bal.value, "lots": lots}
