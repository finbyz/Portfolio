# Copyright (c) 2026, Finbyz Tech Pvt Ltd and contributors
# For license information, please see license.txt
"""
Merger and demerger calculation. Pure functions, no database reads or writes.

Rules (agreed with the client):
- Each old lot keeps its own cost: its cost x unsold qty / total qty. These are scaled
  to the holding value (weighted average books), so with no earlier sale each lot keeps
  exactly what it cost. The last lot takes the paisa difference, so the lots add up to
  the holding value exactly. Lots with no own cost fall back to pending qty.
- Demerger: new cost = old cost x cost %. The last scrip of each lot takes the paisa
  difference, so each lot's cost is kept exactly.
- New qty = old qty x new shares / old shares, rounded down on the total holding of the
  old scrip. The whole shares left over go one each to the oldest lots that have a
  fraction. No cash entry: the full cost stays on the whole shares.
- A lot that gets no whole share of a scrip gives that cost to the oldest lot that does.
"""

from decimal import ROUND_FLOOR, Decimal

from frappe.utils import flt

Q9 = Decimal("0.000000001")


def _dec(value):
	return Decimal(repr(float(value or 0))).quantize(Q9)


def lot_costs(pending_qtys, holding_value, own_costs=None):
	"""Holding value divided over the lots by their own cost (or by qty when there is
	none); the last lot takes the remainder."""
	weights = [flt(c) for c in own_costs] if own_costs and all(flt(c) > 0 for c in own_costs) else None
	weights = weights or [flt(q, 9) for q in pending_qtys]
	total = sum(weights)
	if not total:
		return [0.0 for _ in pending_qtys]
	costs = [flt(flt(holding_value) * w / total, 2) for w in weights[:-1]]
	costs.append(flt(flt(holding_value) - sum(costs), 2))
	return costs


def split_cost(cost, percents):
	"""Split one cost by percents; the last part takes the remainder."""
	parts = [flt(flt(cost) * flt(p) / 100, 2) for p in percents[:-1]]
	parts.append(flt(flt(cost) - sum(parts), 2))
	return parts


def allocate_qty(pending_qtys, new_shares, old_shares):
	"""Entitlement and whole new qty per lot, rounded down on the total.

	Lots must be in purchase order, oldest first.
	Returns (entitlements, new_qtys, dropped_fraction).
	"""
	ratio_new, ratio_old = _dec(new_shares), _dec(old_shares)
	ent = [(_dec(q) * ratio_new / ratio_old).quantize(Q9) for q in pending_qtys]
	total = sum(ent, Decimal(0)).to_integral_value(rounding=ROUND_FLOOR)
	qty = [e.to_integral_value(rounding=ROUND_FLOOR) for e in ent]
	left = total - sum(qty, Decimal(0))
	for i, e in enumerate(ent):
		if left <= 0:
			break
		if e > qty[i]:
			qty[i] += 1
			left -= 1
	dropped = sum(ent, Decimal(0)) - total
	return [float(e) for e in ent], [int(q) for q in qty], float(dropped)


def convert_group(lots, holding_value, targets):
	"""One old scrip into one or more new scrips.

	lots: [{name, pending_qty, own_cost}], oldest first.
	targets: [{script, new_shares, old_shares, cost_percent}].
	Returns {"lots": [{name, pending_qty, cost, rows: [...]}], "targets": [totals per target]}.
	Each row: {script, entitlement, new_qty, new_cost, new_rate}.
	"""
	pending = [flt(l["pending_qty"], 9) for l in lots]
	costs = lot_costs(pending, holding_value, [l.get("own_cost") for l in lots])
	percents = [flt(t.get("cost_percent")) or 100 for t in targets] if len(targets) > 1 else [100]
	cost_parts = [split_cost(c, percents) for c in costs]

	out_lots = [
		{"name": l["name"], "pending_qty": pending[i], "cost": costs[i], "rows": []} for i, l in enumerate(lots)
	]
	totals = []
	for t_idx, target in enumerate(targets):
		ent, qty, dropped = allocate_qty(pending, target["new_shares"], target["old_shares"])
		cost = [parts[t_idx] for parts in cost_parts]

		# Lots with no whole share give their cost to the oldest lot that has shares
		receiver = next((i for i, q in enumerate(qty) if q > 0), None)
		if receiver is not None:
			for i, q in enumerate(qty):
				if q == 0 and cost[i]:
					cost[receiver] = flt(cost[receiver] + cost[i], 2)
					cost[i] = 0.0

		for i, lot in enumerate(out_lots):
			lot["rows"].append(
				{
					"script": target["script"],
					"entitlement": ent[i],
					"new_qty": qty[i],
					"new_cost": cost[i] if qty[i] else 0.0,
					"new_rate": flt(cost[i] / qty[i], 9) if qty[i] else 0.0,
				}
			)
		totals.append(
			{
				"script": target["script"],
				"holding_qty": flt(sum(pending), 9),
				"entitlement": flt(sum(ent), 9),
				"new_qty": sum(qty),
				"dropped_fraction": flt(dropped, 9),
				"new_cost": flt(sum(cost[i] for i in range(len(qty)) if qty[i]), 2),
			}
		)
	return {"lots": out_lots, "targets": totals}
