// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Script Entry", {
	setup(frm) {
		frm.set_query("holding_account", (doc) => ({
			filters: { company: doc.company, root_type: "Asset", is_group: 0 },
		}));
		frm.set_query("funds_debited_from", (doc) => ({
			filters: { company: doc.company, account_type: "Bank", is_group: 0 },
		}));
		frm.set_query("investment_charges_account", (doc) => ({
			filters: { company: doc.company, account_type: "Expense Account", is_group: 0 },
		}));
		frm.set_query("jv_of_entry", (doc) => ({
			filters: { company: doc.company, docstatus: 1 },
		}));
	},

	refresh(frm) {
		if (frm.is_new()) {
			frm.trigger("company");
		}
		if (frm.doc.docstatus === 1 && flt(frm.doc.pending_qty) > 0) {
			frm.add_custom_button(__("Script Exit"), () => {
				frappe.new_doc("Script Exit", { script: frm.doc.script, company: frm.doc.company });
			}, __("Create"));
		}
		render_exits(frm);
		render_split_summary(frm);
	},

	split_date: (frm) => render_split_summary(frm, true),

	split(frm) {
		const rows = frm.doc.split_rows || [];
		if (!rows.length) {
			frappe.msgprint(__("Please add at least one row in the <strong>Script Entry Split</strong> table."));
			return;
		}
		frappe.confirm(
			__("This will mark the document as Exited and create new Script Entry document(s) for each row. Continue?"),
			async () => {
				// Rows are entered after submit, so save them first (Update)
				if (frm.is_dirty()) await frm.save("Update");
				frappe.call({
					method: "portfolio.portfolio.doctype.script_entry.script_entry.process_split",
					args: { name: frm.doc.name },
					freeze: true,
					freeze_message: __("Processing Split..."),
					callback: (r) => {
						if (r.message) {
							frappe.msgprint(__("Created: {0}", [
								r.message.map((d) => frappe.utils.get_form_link("Script Entry", d, true)).join(", "),
							]));
						}
						frm.reload_doc();
					},
				});
			}
		);
	},

	company(frm) {
		if (!frm.doc.company || frm.doc.docstatus !== 0) return;
		frappe.db.get_value(
			"Company",
			frm.doc.company,
			["bank_account", "capital_account", "investment_charges_account", "default_currency"],
			(v) => {
				if (!v) return;
				if (!frm.doc.funds_debited_from) frm.set_value("funds_debited_from", v.bank_account);
				if (!frm.doc.holding_account) frm.set_value("holding_account", v.capital_account);
				if (!frm.doc.investment_charges_account) frm.set_value("investment_charges_account", v.investment_charges_account);
				frm.set_value("currency", v.default_currency);
			}
		);
	},

	qty: (frm) => frm.trigger("calculate"),
	entry_price: (frm) => frm.trigger("calculate"),
	entry_charges: (frm) => frm.trigger("calculate"),
	total_cost_of_ownership: (frm) => frm.trigger("calculate"),
	set_entry_charges_manually: (frm) => frm.trigger("calculate"),

	calculate(frm) {
		const amount = flt(flt(frm.doc.qty) * flt(frm.doc.entry_price), 2);
		frm.doc.entry_amount = amount;
		if (frm.doc.set_entry_charges_manually) {
			frm.doc.total_cost_of_ownership = flt(amount + flt(frm.doc.entry_charges), 2);
		} else {
			if (flt(frm.doc.total_cost_of_ownership) < amount) frm.doc.total_cost_of_ownership = amount;
			frm.doc.entry_charges = flt(flt(frm.doc.total_cost_of_ownership) - amount, 2);
		}
		frm.refresh_fields(["entry_amount", "total_cost_of_ownership", "entry_charges"]);
	},
});

function render_exits(frm) {
	const wrapper = frm.get_field("exits_html").$wrapper;
	if (frm.doc.docstatus !== 1) {
		wrapper.empty();
		return;
	}
	frappe.call({
		method: "portfolio.portfolio.doctype.script_entry.script_entry.get_lot_exits",
		args: { script_entry: frm.doc.name },
		callback: (r) => {
			const rows = r.message || [];
			if (!rows.length) {
				wrapper.html(`<div class="text-muted small">${__("No exits from this lot yet.")}</div>`);
				return;
			}
			const fmt = (v, t) => frappe.format(v, { fieldtype: t });
			let html = `<table class="table table-bordered table-sm small"><thead><tr>
				<th>${__("Script Exit")}</th><th>${__("Exit Date")}</th>
				<th class="text-right">${__("Qty From This Lot")}</th>
				<th class="text-right">${__("Pending After")}</th>
				<th class="text-right">${__("Exit Price")}</th>
				<th class="text-right">${__("Cost Rate (Average)")}</th></tr></thead><tbody>`;
			rows.forEach((x) => {
				html += `<tr>
					<td><a href="${frappe.utils.get_form_link("Script Exit", x.name)}">${frappe.utils.escape_html(x.name)}</a></td>
					<td>${fmt(x.exit_date, "Date")}</td>
					<td class="text-right">${fmt(x.qty, "Float")}</td>
					<td class="text-right">${fmt(x.pending_after, "Float")}</td>
					<td class="text-right">${fmt(x.exit_price, "Float")}</td>
					<td class="text-right">${fmt(x.cost_rate, "Float")}</td></tr>`;
			});
			wrapper.html(html + "</tbody></table>");
		},
	});
}

frappe.ui.form.on("Script Corporate Action Split", {
	percentage: (frm, cdt, cdn) => split_row_changed(frm, cdt, cdn, "percentage"),
	qty: (frm, cdt, cdn) => split_row_changed(frm, cdt, cdn, "qty"),
	rate: (frm, cdt, cdn) => split_row_changed(frm, cdt, cdn, "rate"),
	amount: (frm, cdt, cdn) => split_row_changed(frm, cdt, cdn, "amount"),
	split_rows_remove: (frm) => render_split_summary(frm),
});

// Required Split Amount (pending qty x moving rate), cached by render_split_summary
function get_split_value(frm) {
	if (frm._split_value !== undefined) return Promise.resolve(frm._split_value);
	return frappe
		.call({
			method: "portfolio.portfolio.doctype.script_entry.script_entry.get_split_summary",
			args: { name: frm.doc.name, split_date: frm.doc.split_date },
		})
		.then((r) => (frm._split_value = flt((r.message || {}).value)));
}

// Percentage wise: Cost Amount = Required Split Amount x %, Per Share Price = Cost Amount / Qty
function apply_percentage(row, split_value) {
	row.amount = flt((flt(split_value) * flt(row.percentage)) / 100, 2);
	row.rate = flt(row.qty) > 0 ? flt(flt(row.amount) / flt(row.qty), 4) : 0;
}

async function split_row_changed(frm, cdt, cdn, field) {
	if (frm.doctype !== "Script Entry") return;
	const row = locals[cdt][cdn];
	const q = flt(row.qty);
	const split_value = await get_split_value(frm);
	if (field === "amount") {
		// Typing an amount by hand sets the percentage from it
		row.percentage = split_value > 0 ? flt((flt(row.amount) * 100) / split_value, 4) : 0;
		if (q > 0) row.rate = flt(flt(row.amount) / q, 4);
	} else if (field === "rate") {
		row.amount = flt(q * flt(row.rate), 2);
		row.percentage = split_value > 0 ? flt((flt(row.amount) * 100) / split_value, 4) : 0;
	} else if (flt(row.percentage) > 0) {
		apply_percentage(row, split_value);
	} else if (flt(row.rate) > 0) {
		row.amount = flt(q * flt(row.rate), 2);
	} else if (flt(row.amount) > 0 && q > 0) {
		row.rate = flt(flt(row.amount) / q, 4);
	}
	frm.refresh_field("split_rows");
	render_split_summary(frm);
}

function render_split_summary(frm, reapply_percentage) {
	const wrapper = frm.get_field("split_summary_html").$wrapper;
	if (frm.doc.docstatus !== 1 || (!frm.doc.is_split && flt(frm.doc.pending_qty) <= 0)) {
		wrapper.empty();
		return;
	}
	if (frm.doc.is_split) reapply_percentage = false;
	frappe.call({
		method: "portfolio.portfolio.doctype.script_entry.script_entry.get_split_summary",
		args: { name: frm.doc.name, split_date: frm.doc.split_date },
		callback: (r) => {
			const t = r.message || {};
			const currency = frm.doc.currency;
			frm._split_value = flt(t.value);
			if (reapply_percentage) {
				// Split Date changes the moving rate, so percentage rows get new amounts
				(frm.doc.split_rows || []).forEach((row) => {
					if (flt(row.percentage) > 0) apply_percentage(row, t.value);
				});
				frm.refresh_field("split_rows");
			}
			let qty = 0, amount = 0, percentage = 0;
			(frm.doc.split_rows || []).forEach((row) => {
				qty += flt(row.qty);
				amount += flt(row.amount);
				percentage += flt(row.percentage);
			});
			const diff_amount = flt(flt(t.value) - amount, 2);
			const amount_ok = Math.abs(diff_amount) < 0.01;

			let badge;
			if (t.is_split) {
				badge = `<span class="indicator-pill blue">${__("Split Done")}</span>`;
			} else if (amount_ok) {
				badge = `<span class="indicator-pill green">${__("Amount Matched")}</span>`;
			} else {
				badge = `<span class="indicator-pill red">${diff_amount > 0
					? `${__("Need Amount")}: ${format_currency(diff_amount, currency)}`
					: `${__("Excess Amount")}: ${format_currency(Math.abs(diff_amount), currency)}`}</span>`;
			}

			wrapper.html(`
				<div class="mb-2">${badge}</div>
				<table class="table table-bordered table-sm small">
					<tr><td>${__("Required Split Amount")}</td>
						<td class="text-right"><b>${format_currency(t.value, currency)}</b></td>
						<td class="text-muted">${format_number(t.qty, null, 4)} ${__("Pending Qty")} x ${format_number(t.rate, null, 4)} ${__("Moving Rate")}</td></tr>
					<tr><td>${__("Total Entered Amount")}</td>
						<td class="text-right">${format_currency(amount, currency)}</td>
						<td class="text-muted">${__("Sum of rows")}</td></tr>
					<tr><td>${__("Amount Remaining / Needed")}</td>
						<td class="text-right">${format_currency(diff_amount, currency)}</td><td></td></tr>
					<tr><td>${__("Total Percentage")}</td>
						<td class="text-right">${format_number(percentage, null, 4)}%</td>
						<td class="text-muted">${__("Should be 100%")}</td></tr>
					<tr><td>${__("Total Qty Entered")}</td>
						<td class="text-right">${format_number(qty, null, 4)}</td><td></td></tr>
				</table>`);
		},
	});
}
