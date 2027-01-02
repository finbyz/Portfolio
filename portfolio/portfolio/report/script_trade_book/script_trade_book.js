// Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
// For license information, please see license.txt

frappe.query_reports["Script Trade Book"] = {
	filters: [
		{ fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company",
			default: frappe.defaults.get_user_default("Company") },
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", reqd: 1,
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", reqd: 1,
			default: frappe.datetime.get_today() },
		{ fieldname: "script", label: __("Script"), fieldtype: "Link", options: "Script" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && column.fieldname === "transaction_type" && data.transaction_type) {
			return type_pill(data.transaction_type);
		}
		if (data && column.fieldname === "in_qty" && flt(data.in_qty) > 0) {
			value = `<span style="color:var(--green-600); font-weight:600">${value}</span>`;
		}
		if (data && column.fieldname === "out_qty" && flt(data.out_qty) > 0) {
			value = `<span style="color:var(--red-500); font-weight:600">${value}</span>`;
		}
		if (data && data.bold) value = `<b>${value}</b>`;
		if (data && column.fieldname === "profit_loss" && flt(data.profit_loss) < 0) {
			value = `<span style="color:var(--red-500)">${value}</span>`;
		}
		return value;
	},
};

// Same colours as the Script-Wise Trade Book Report (Investment Portfolio flow)
const TYPE_PILLS = {
	Opening: { cls: "blue" },
	Purchase: { cls: "green" },
	Sale: { cls: "orange" },
	Bonus: { cls: "purple", style: "background-color: #ede9fe; color: #6b21a8; font-weight: 500;" },
	"Split In": { cls: "yellow", style: "background-color: #fef9c3; color: #854d0e; font-weight: 500;" },
	"Split Out": { cls: "yellow", style: "background-color: #fef9c3; color: #854d0e; font-weight: 500;" },
	"Merger In": { cls: "cyan", style: "background-color: #cffafe; color: #155e75; font-weight: 500;" },
	"Merger Out": { cls: "cyan", style: "background-color: #cffafe; color: #155e75; font-weight: 500;" },
	"Demerger In": { cls: "pink", style: "background-color: #fce7f3; color: #9d174d; font-weight: 500;" },
	"Demerger Out": { cls: "pink", style: "background-color: #fce7f3; color: #9d174d; font-weight: 500;" },
	Closing: { cls: "gray" },
};

function type_pill(type) {
	const p = TYPE_PILLS[type];
	const label = frappe.utils.escape_html(__(type));
	if (!p) return label;
	return `<span class="indicator-pill ${p.cls}" style="${p.style || ""}">${label}</span>`;
}
