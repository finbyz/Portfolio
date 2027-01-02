// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.ui.form.on("Script Corporate Action", {
	setup(frm) {
		// Split lots are cancelled by this document's own on_cancel, which also restores
		// the source lot and the holding. Without this, "Cancel All" cancels those lots
		// first and Script Entry refuses ("cancel that corporate action instead").
		frm.ignore_doctypes_on_cancel_all = ["Script Entry", "Script Ledger Entry"];
	},
	refresh(frm) {
		set_conversion_labels(frm);
		if (frm.doc.docstatus === 0 && is_conversion(frm)) {
			frm.set_intro(
				frm.doc.action_type === "Merger"
					? __("Set the New Scrip, then add each old scrip in Old Scrips with its ratio. Save to see the preview, nothing changes until Submit.")
					: __("Set the Old Scrip, then add each resulting scrip in Resulting Scrips with its ratio and Cost % (total 100). Save to see the preview, nothing changes until Submit."),
				"blue"
			);
		}
		if (frm.doc.docstatus === 0 && frm.doc.action_type === "Split" && !frm.is_new()) {
			frm.set_intro(
				__("Total cost of the split rows must equal the Holding Value {0}.", [
					format_currency(frm.doc.balance_value),
				]),
				"blue"
			);
		}
	},
	action_type(frm) {
		if (frm.doc.action_type !== "Split") frm.clear_table("split_rows");
		frm.refresh_field("split_rows");
		// Each type keeps only its own table
		if (frm.doc.action_type !== "Merger") frm.clear_table("scrip_rows");
		if (frm.doc.action_type !== "Demerger") frm.clear_table("demerger_rows");
		if (!is_conversion(frm)) frm.clear_table("conversions");
		frm.refresh_fields(["scrip_rows", "demerger_rows", "conversions"]);
		frm.refresh();
	},
});

frappe.ui.form.on("Script Corporate Action Split", {
	qty: (frm, cdt, cdn) => set_amount(frm, cdt, cdn),
	rate: (frm, cdt, cdn) => set_amount(frm, cdt, cdn),
});

function set_amount(frm, cdt, cdn) {
	if (frm.doctype !== "Script Corporate Action") return;
	const row = locals[cdt][cdn];
	if (flt(row.qty) && flt(row.rate)) {
		frappe.model.set_value(cdt, cdn, "amount", flt(flt(row.qty) * flt(row.rate), 2));
	}
}

// Read-only Ratio (New : Old) follows New Ratio and Old Ratio, in both tables
const ratio_events = {
	new_shares: (frm, cdt, cdn) => set_ratio_text(frm, cdt, cdn),
	old_shares: (frm, cdt, cdn) => set_ratio_text(frm, cdt, cdn),
};

frappe.ui.form.on("Script Corporate Action Scrip", {
	...ratio_events,
	scrip_rows_add: (frm, cdt, cdn) => set_ratio_text(frm, cdt, cdn),
});

frappe.ui.form.on("Script Corporate Action Demerger", {
	...ratio_events,
	demerger_rows_add(frm, cdt, cdn) {
		set_ratio_text(frm, cdt, cdn);
		// A new row starts with the Cost % still left to reach 100
		const row = locals[cdt][cdn];
		const left = flt(100 - total_cost_percent(frm), 4);
		if (left > 0) row.cost_percent = left;
		frm.refresh_field("demerger_rows");
		show_cost_total(frm);
	},
	cost_percent: (frm) => show_cost_total(frm),
	demerger_rows_remove: (frm) => show_cost_total(frm),
});

frappe.ui.form.on("Script Corporate Action", {
	script(frm) {
		// Demerger: the old scrip usually continues, so add it as the first row with all the cost
		if (frm.doc.action_type !== "Demerger" || !frm.doc.script || frm.doc.docstatus !== 0) return;
		if ((frm.doc.demerger_rows || []).length) return;
		frm.add_child("demerger_rows", { script: frm.doc.script, new_shares: 1, old_shares: 1, share_ratio: "1 : 1", cost_percent: 100 });
		frm.refresh_field("demerger_rows");
		show_cost_total(frm);
	},
});

function set_ratio_text(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	if (flt(row.new_shares) > 0 && flt(row.old_shares) > 0) {
		row.share_ratio = `${flt(row.new_shares)} : ${flt(row.old_shares)}`;
		frm.refresh_field(row.parentfield);
	}
}

function total_cost_percent(frm) {
	return (frm.doc.demerger_rows || []).reduce((sum, r) => sum + flt(r.cost_percent), 0);
}

// Live total under the Resulting Scrips table
function show_cost_total(frm) {
	if (frm.doc.action_type !== "Demerger") return;
	const total = flt(total_cost_percent(frm), 4);
	const left = flt(100 - total, 4);
	const color = Math.abs(left) < 0.0001 ? "green" : "red";
	const text = Math.abs(left) < 0.0001
		? __("Cost % total 100. The old cost will be divided exactly.")
		: left > 0
			? __("Cost % total {0}. {1} more needed to reach 100.", [total, left])
			: __("Cost % total {0}. {1} too much.", [total, Math.abs(left)]);
	frm.set_df_property("demerger_rows", "description",
		`${__("One row per scrip after the demerger, with its ratio and Cost %. Keep the old scrip at 1 : 1.")} <span class="indicator-pill ${color}">${text}</span>`);
}

function is_conversion(frm) {
	return ["Merger", "Demerger"].includes(frm.doc.action_type);
}

// Labels only change on screen; Bonus and Split keep "Script" and "Posting Date"
function set_conversion_labels(frm) {
	const type = frm.doc.action_type;
	frm.set_df_property("script", "label",
		type === "Merger" ? __("New Scrip (Merged Into)") : type === "Demerger" ? __("Old Scrip") : __("Script"));
	frm.set_df_property("posting_date", "label", is_conversion(frm) ? __("Record Date") : __("Posting Date"));
	show_cost_total(frm);
}
