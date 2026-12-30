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

## Inventory exceptions

The report uses the latest snapshot per product and warehouse. The defaults are
50 minimum units and 1,500 maximum units. Override the thresholds per run.
Flags can overlap and only rows with an exception appear in the report.

| Flag or measure | Rule |
|---|---|
| Out of stock | On-hand units equal zero. |
| Low stock | Positive on-hand units strictly below the minimum. |
| Excess stock | On-hand units strictly above the maximum. |
| Days of coverage | On-hand units divided by average daily requested demand over observed dates in the trailing 30 calendar days, ending on the snapshot date. Blank for zero or missing demand. |
| Slow moving | Positive stock with zero observed demand over the lookback, or coverage of at least 90 days. Missing history alone does not trigger this flag. |
| Excess capital | Units above the maximum multiplied by snapshot unit cost. |

High risk applies to out-of-stock rows or rows that are both excess and
slow-moving. Medium applies to remaining low-stock or excess rows. Low
applies to remaining slow-moving rows.

```powershell
python -m src.analytics.inventory_exceptions
python -m src.analytics.inventory_exceptions --minimum-units 40 --maximum-units 1200 --warehouse WH-01 --product PRD-0001 --category Unclassified --output reports/filtered_inventory.csv
```

The default output is `reports/inventory_report.csv`. Repeat a filter flag for
multiple values. Filters across dimensions are combined with AND. Synthetic
products default to `Unclassified`. Provide `--products-csv` with unique
`product_id` and `category` columns to report against another category master.
