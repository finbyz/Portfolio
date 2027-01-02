// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.listview_settings["Script Entry"] = {
	add_fields: ["status", "qty", "bonus_qty", "pending_qty", "docstatus", "script", "company"],

	get_indicator(doc) {
		if (doc.docstatus !== 1) return;
		if (flt(doc.pending_qty) <= 0) return [__("Exited"), "gray", "status,=,Exited"];
		if (doc.status === "Partially Exited") return [__("Partially Exited"), "red", "status,=,Partially Exited"];
		return [__("Holding"), "orange", "status,=,Holding"];
	},

	onload(listview) {
		listview.page.add_inner_button(__("Apply Bonus"), () => show_bonus_dialog(listview));
		if (frappe.boot.portfolio_can_convert !== false) {
			["Merger", "Demerger"].forEach((type) => {
				listview.page.add_inner_button(__(type), () => new_conversion(listview, type));
			});
		}
	},
};

function show_bonus_dialog(listview) {
	const dialog = new frappe.ui.Dialog({
		title: __("Apply Bonus"),
		fields: [
			{ fieldname: "company", fieldtype: "Link", label: __("Company"), options: "Company", reqd: 1,
				default: frappe.defaults.get_user_default("Company"), onchange: () => update_holding(dialog) },
			{ fieldname: "script", fieldtype: "Link", label: __("Script"), options: "Script", reqd: 1,
				onchange: () => update_holding(dialog) },
			{ fieldname: "date", fieldtype: "Date", label: __("Bonus Date"), reqd: 1,
				default: frappe.datetime.get_today(), onchange: () => update_holding(dialog) },
			{ fieldname: "cb", fieldtype: "Column Break" },
			{ fieldname: "holding_qty", fieldtype: "Float", label: __("Holding Qty"), read_only: 1 },
			{ fieldname: "ratio", fieldtype: "Float", label: __("Ratio"), reqd: 1,
				description: __("Bonus shares per share held. 1:1 is 1, 1:2 is 0.5."),
				onchange: () => calc_post_bonus(dialog) },
			{ fieldname: "post_bonus_qty", fieldtype: "Float", label: __("Qty After Bonus"), read_only: 1 },
		],
		primary_action_label: __("Apply"),
		primary_action(values) {
			if (!flt(values.holding_qty)) {
				frappe.msgprint(__("No holding of {0} on this date.", [values.script]));
				return;
			}
			frappe.call({
				method: "portfolio.portfolio.doctype.script_entry.script_entry.apply_bonus",
				args: { script: values.script, company: values.company, ratio: values.ratio, posting_date: values.date },
				freeze: true,
				callback: (r) => {
					dialog.hide();
					if (r.message) {
						frappe.msgprint(__("Bonus of {0} shares applied to {1} lot(s).",
							[format_number(r.message.total_qty_change, null, 4), r.message.lots]));
					}
					listview.refresh();
				},
			});
		},
	});
	dialog.show();
}

function update_holding(dialog) {
	const { script, company, date } = dialog.get_values(true);
	if (!script || !company || !date) {
		dialog.set_value("holding_qty", 0).then(() => calc_post_bonus(dialog));
		return;
	}
	frappe.call({
		method: "portfolio.portfolio.doctype.script_entry.script_entry.get_bonus_holding",
		args: { script, company, posting_date: date },
		callback: (r) => dialog.set_value("holding_qty", (r.message || {}).qty || 0).then(() => calc_post_bonus(dialog)),
	});
}

function calc_post_bonus(dialog) {
	const qty = flt(dialog.get_value("holding_qty"));
	const ratio = flt(dialog.get_value("ratio"));
	dialog.set_value("post_bonus_qty", qty && ratio ? qty + qty * ratio : 0);
}

// Merger / Demerger from the list. Selected entries fill the form: Merger gets one row per
// selected scrip, Demerger gets the selected scrip as the old scrip. The whole unsold
// holding of each scrip on the record date moves, not only the selected entries.
function new_conversion(listview, type) {
	const selected = listview.get_checked_items().filter((d) => d.docstatus === 1 && flt(d.pending_qty) > 0);
	const scrips = [...new Set(selected.map((d) => d.script))];
	const companies = [...new Set(selected.map((d) => d.company))];
	if (companies.length > 1) {
		frappe.msgprint(__("Select entries of one company only."));
		return;
	}
	if (type === "Demerger" && scrips.length > 1) {
		frappe.msgprint(__("A Demerger is for one old scrip. Select entries of one scrip only."));
		return;
	}
	frappe.model.with_doctype("Script Corporate Action", () => {
		const doc = frappe.model.get_new_doc("Script Corporate Action");
		doc.action_type = type;
		doc.company = companies[0] || frappe.defaults.get_user_default("Company");
		if (type === "Demerger" && scrips.length) {
			doc.script = scrips[0];
			// The old scrip usually continues: first row with all the cost, reduce it when adding scrips
			const row = frappe.model.add_child(doc, "demerger_rows");
			Object.assign(row, { script: scrips[0], new_shares: 1, old_shares: 1, share_ratio: "1 : 1", cost_percent: 100 });
		}
		if (type === "Merger") {
			scrips.forEach((script) => {
				const row = frappe.model.add_child(doc, "scrip_rows");
				row.script = script;
				row.new_shares = 1;
				row.old_shares = 1;
				row.share_ratio = "1 : 1";
			});
		}
		frappe.set_route("Form", "Script Corporate Action", doc.name);
		if (selected.length) {
			frappe.show_alert({
				message: __("The whole unsold holding of each scrip on the record date will move, not only the selected entries."),
				indicator: "blue",
			});
		}
	});
}
