# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ScriptLedgerEntry(Document):
	def on_trash(self):
		import frappe

		frappe.throw("Script Ledger Entry cannot be deleted. Cancel the source document instead.")


def on_doctype_update():
	import frappe

	frappe.db.add_index("Script Ledger Entry", ["script", "company", "posting_date"])
	frappe.db.add_index("Script Ledger Entry", ["voucher_type", "voucher_no"])
