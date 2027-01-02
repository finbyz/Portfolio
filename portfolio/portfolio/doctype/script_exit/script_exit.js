// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Script Exit", {
	setup(frm) {
		frm.set_query("bank_account", (doc) => ({
			filters: { company: doc.company, account_type: "Bank", is_group: 0 },
		}));
		frm.set_query("holding_account", (doc) => ({
			filters: { company: doc.company, root_type: "Asset", is_group: 0 },
		}));
		frm.set_query("investment_charges_account", (doc) => ({
			filters: { company: doc.company, is_group: 0 },
		}));
		frm.set_query("profit_account", (doc) => ({
			filters: { company: doc.company, is_group: 0, root_type: ["in", ["Income", "Expense"]] },
		}));
	},

	refresh(frm) {
		// Saved drafts already carry the preview set by the server in validate().
		// Re-running it here would rebuild the lots table and mark the form dirty.
		if (frm.is_new()) frm.trigger("company");
	},

	company(frm) {
		if (!frm.doc.company || frm.doc.docstatus !== 0) return;
		frappe.db.get_value(
			"Company",
			frm.doc.company,
			["bank_account", "investment_charges_account", "investment_income_account", "default_currency"],
			(v) => {
				if (!v) return;
				if (!frm.doc.bank_account) frm.set_value("bank_account", v.bank_account);
				if (!frm.doc.investment_charges_account) frm.set_value("investment_charges_account", v.investment_charges_account);
				if (!frm.doc.profit_account) frm.set_value("profit_account", v.investment_income_account);
				frm.set_value("currency", v.default_currency);
			}
		);
		frm.trigger("preview");
	},

	script: (frm) => frm.trigger("preview"),
	exit_date: (frm) => frm.trigger("preview"),
	exit_qty(frm) {
		frm.trigger("calculate");
		frm.trigger("preview");
	},
	exit_price: (frm) => frm.trigger("calculate"),
	exit_charges: (frm) => frm.trigger("calculate"),
	set_charges(frm) {
		if (!frm.doc.set_charges) frm.doc.exit_charges = 0;
		frm.trigger("calculate");
	},

	calculate(frm) {
		const amount = flt(flt(frm.doc.exit_qty) * flt(frm.doc.exit_price), 2);
		frm.doc.exit_amount = amount;
		frm.doc.net_exit_amount = flt(amount - flt(frm.doc.exit_charges), 2);
		frm.refresh_fields(["exit_amount", "net_exit_amount", "exit_charges"]);
	},

	preview(frm) {
		if (!frm.doc.script || !frm.doc.company || !frm.doc.exit_date || frm.doc.docstatus !== 0) return;
		frappe.call({
			method: "portfolio.portfolio.doctype.script_exit.script_exit.get_exit_preview",
			args: {
				script: frm.doc.script,
				company: frm.doc.company,
				exit_date: frm.doc.exit_date,
				exit_qty: frm.doc.exit_qty || 0,
			},
			callback: (r) => {
				const d = r.message || {};
				frm.doc.available_qty = d.available_qty;
				frm.doc.moving_rate_preview = d.moving_rate;
				frm.doc.lots = [];
				(d.lots || []).forEach((l) => {
					const row = frm.add_child("lots");
					Object.assign(row, {
						script_entry: l.script_entry,
						entry_date: l.entry_date,
						entry_rate: l.entry_rate,
						pending_before: l.pending_before,
						qty: l.qty,
						pending_after: l.pending_after,
					});
					if (!frm.doc.holding_account && l.holding_account) frm.doc.holding_account = l.holding_account;
				});
				frm.refresh_fields(["available_qty", "moving_rate_preview", "lots", "holding_account"]);
				if (flt(frm.doc.exit_qty) > flt(d.available_qty)) {
					frappe.show_alert({
						message: __("Exit Qty is more than the balance {0} on this date.", [d.available_qty]),
						indicator: "red",
					});
				}
			},
		});
	},
});
