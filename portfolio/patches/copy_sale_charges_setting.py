import frappe


def execute():
	"""Sale charges had no setting of their own, they followed Add Purchase Charges to Cost.
	Copy that value so existing sites keep the same sale behaviour."""
	value = frappe.db.get_single_value("Portfolio Settings", "capitalise_purchase_charges")
	frappe.db.set_single_value("Portfolio Settings", "deduct_sale_charges_from_proceeds", 1 if value else 0)
