# KPI definitions

## Inventory

Call `calculate_inventory_metrics(snapshots, demand, products, start_date=...,
end_date=...)` from `src.analytics.inventory_metrics`. Supply validated inventory
and demand records and the product master with `product_id`, `category`, and
`standard_unit_cost`. The inclusive date range applies to snapshot and demand
dates. Optional `categories` and `warehouse_ids` filters apply to both datasets.

| KPI | Formula |
|---|---|
| Total units | Sum on-hand units from the latest snapshot within the period for each selected product and warehouse. |
| Inventory value | Sum latest on-hand units multiplied by each snapshot's unit cost. |
| Average inventory value | Sum snapshot values by date, then average the daily totals across observed snapshot dates. |
| Cost of goods sold (COGS) | Sum fulfilled demand units multiplied by the matching product's standard unit cost. |
| Inventory turnover | Period COGS divided by average inventory value. |
| Days inventory outstanding (DIO) | Inclusive calendar days in the period divided by period turnover. |
| Stockout rate | Zero-on-hand snapshot rows divided by all selected snapshot rows in the period. |
| Availability | One minus stockout rate. |

Stockout and availability are proportions. Missing snapshots are excluded from
the denominators. A product and warehouse can have a different latest snapshot
date from another pair. Empty selections yield zero totals and COGS, with
`None` for undefined averages and rates. Zero inventory value makes turnover
undefined. Zero turnover makes DIO undefined. Standard-cost COGS is an estimate
and uses the supplied product master cost throughout the period.
