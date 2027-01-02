// Copyright (c) 2026, finbyz and contributors
// For license information, please see license.txt

frappe.ui.form.on("Script", {
	refresh(frm) {
		if (frm.is_new()) return;
		render_holdings(frm);

		frm.add_custom_button(__("Script Entry"), () => {
			frappe.new_doc("Script Entry", { script: frm.doc.name });
		}, __("Create"));
		frm.add_custom_button(__("Script Exit"), () => {
			frappe.new_doc("Script Exit", { script: frm.doc.name });
		}, __("Create"));
		frm.add_custom_button(__("Corporate Action"), () => {
			frappe.new_doc("Script Corporate Action", { script: frm.doc.name });
		}, __("Create"));

		frm.add_custom_button(__("Script Trade Book"), () => {
			frappe.set_route("query-report", "Script Trade Book", { script: frm.doc.name });
		}, __("View"));

		if (frappe.user.has_role(["System Manager", "Accounts Manager"])) {
			frm.add_custom_button(__("Rebuild Balance"), () => {
				frappe.call({
					method: "portfolio.portfolio.script_ledger.rebuild_script_balance",
					args: { script: frm.doc.name },
					freeze: true,
					callback: () => frm.reload_doc(),
				});
			}, __("View"));
		}
	},
});

function render_holdings(frm) {
	const wrapper = frm.get_field("holdings_html").$wrapper;
	wrapper.html(`<div class="text-muted small">${__("Loading holdings...")}</div>`);
	frappe.call({
		method: "portfolio.portfolio.script_ledger.get_holdings",
		args: { script: frm.doc.name },
		callback: (r) => {
			const data = r.message || {};
			const lots = data.lots || [];
			const fmt = (v, t, o) => frappe.format(v, { fieldtype: t, options: o });
			let html = "";

			(data.mismatch || []).forEach((m) => {
				html += `<div class="alert alert-warning small">${__(
					"{0}: open lots show {1} qty but the ledger shows {2}. Use View > Rebuild Balance.",
					[m.company, m.lot_qty, m.ledger_qty]
				)}</div>`;
			});

			const balances = (data.balances || []).filter((b) => flt(b.qty));
			if (balances.length > 1) {
				html += `<table class="table table-bordered table-sm small"><thead><tr>
					<th>${__("Company")}</th><th class="text-right">${__("Balance Qty")}</th>
					<th class="text-right">${__("Moving Rate")}</th><th class="text-right">${__("Holding Value")}</th>
					</tr></thead><tbody>`;
				balances.forEach((b) => {
					html += `<tr><td>${frappe.utils.escape_html(b.company)}</td>
						<td class="text-right">${fmt(b.qty, "Float")}</td>
						<td class="text-right">${fmt(b.rate, "Float")}</td>
						<td class="text-right">${fmt(b.value, "Currency")}</td></tr>`;
				});
				html += `</tbody></table>`;
			}

			if (!lots.length) {
				wrapper.html(html + `<div class="text-muted small">${__("No open lots.")}</div>`);
				return;
			}

			html += `<table class="table table-bordered table-sm small">
				<thead><tr>
					<th>${__("Company")}</th><th>${__("Script Entry")}</th><th>${__("Date")}</th>
					<th class="text-right">${__("Qty")}</th><th class="text-right">${__("Bonus")}</th>
					<th class="text-right">${__("Pending Qty")}</th><th class="text-right">${__("Entry Rate (info)")}</th>
					<th>${__("Status")}</th>
				</tr></thead><tbody>`;
			lots.forEach((l) => {
				html += `<tr>
					<td>${frappe.utils.escape_html(l.company)}</td>
					<td><a href="${frappe.utils.get_form_link("Script Entry", l.name)}">${frappe.utils.escape_html(l.name)}</a></td>
					<td>${fmt(l.posting_date, "Date")}</td>
					<td class="text-right">${fmt(l.qty, "Float")}</td>
					<td class="text-right">${fmt(l.bonus_qty, "Float")}</td>
					<td class="text-right">${fmt(l.pending_qty, "Float")}</td>
					<td class="text-right">${fmt(l.entry_price, "Float")}</td>
					<td>${__(l.status)}</td>
				</tr>`;
			});
			html += `</tbody></table>
				<div class="text-muted small">${__(
					"Lots show which purchase the qty is still pending in (FIFO). Book value is always Balance Qty x Moving Rate, not the lot rates."
				)}</div>`;
			wrapper.html(html);
		},
	});
}
