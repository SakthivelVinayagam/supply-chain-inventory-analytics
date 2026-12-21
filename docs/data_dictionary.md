# Data Dictionary

## Conventions

- Source files use UTF-8 encoded CSV with a single header row.
- Column names use `snake_case`.
- IDs are case-sensitive strings, must be unique within their entity, and must
  not contain leading or trailing whitespace.
- Dates use ISO 8601 calendar format `YYYY-MM-DD` and contain no time component.
- Monetary values use decimal numbers rather than binary floating-point values.
- Quantities are whole units and therefore use nonnegative integers.
- Required fields must not be null or blank.

The five raw datasets are related as follows:

```text
suppliers ──< purchase_orders ──< shipments
                    │
products ───────────┼──< inventory
     │              │        >── warehouses
     └──────────────┴──< demand_history >── warehouses
```

`product_id` and `warehouse_id` are shared business keys. They do not have
separate raw master files in the current repository, so every occurrence must
use the same canonical value across all datasets.

## `data/raw/inventory.csv`

One row represents the end-of-day inventory snapshot for one product at one
warehouse. The composite primary key is (`product_id`, `warehouse_id`,
`snapshot_date`).

| Field | Type | Required | Key / relationship | Valid values and rules |
|---|---|---:|---|---|
| `product_id` | string, max 50 chars | Yes | Composite PK; shared product key | Pattern `^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$` |
| `warehouse_id` | string, max 50 chars | Yes | Composite PK; shared warehouse key | Pattern `^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$` |
| `snapshot_date` | date | Yes | Composite PK | ISO date; not later than the dataset extraction date |
| `quantity_on_hand` | integer | Yes | — | `0` to `2,147,483,647` |
| `unit_cost` | decimal(12,2) | Yes | — | Greater than or equal to `0.00`; maximum `9,999,999,999.99` |

Inventory value for a row is `quantity_on_hand × unit_cost`; it is derived and
is not stored in the raw file.

## `data/raw/suppliers.csv`

One row represents one supplier. The primary key is `supplier_id`.

| Field | Type | Required | Key / relationship | Valid values and rules |
|---|---|---:|---|---|
| `supplier_id` | string, max 50 chars | Yes | PK; referenced by `purchase_orders.supplier_id` | Pattern `^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$` |
| `supplier_name` | string, max 150 chars | Yes | — | Nonblank after trimming |
| `contracted_lead_time_days` | integer | Yes | — | `0` to `365` calendar days |
| `quality_score` | decimal(5,2) | Yes | — | `0.00` to `100.00`, inclusive |
| `defect_rate` | decimal(7,6) | Yes | — | `0.000000` to `1.000000`, inclusive |
| `on_time_delivery_rate` | decimal(7,6) | Yes | — | `0.000000` to `1.000000`, inclusive |

Rates are stored as proportions: for example, `0.975000` represents 97.5%.

## `data/raw/purchase_orders.csv`

One row represents one product line on a purchase order. The primary key is
`purchase_order_id`. A purchase order ID therefore identifies exactly one
supplier, product, and destination warehouse in this initial design.

| Field | Type | Required | Key / relationship | Valid values and rules |
|---|---|---:|---|---|
| `purchase_order_id` | string, max 50 chars | Yes | PK; referenced by `shipments.purchase_order_id` | Pattern `^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$` |
| `supplier_id` | string, max 50 chars | Yes | FK → `suppliers.supplier_id` | Must exist in `suppliers.csv` |
| `product_id` | string, max 50 chars | Yes | Shared product key | Must use the canonical product ID |
| `warehouse_id` | string, max 50 chars | Yes | Shared warehouse key | Must use the canonical destination warehouse ID |
| `order_date` | date | Yes | — | ISO date |
| `expected_delivery_date` | date | Yes | — | On or after `order_date` |
| `ordered_quantity` | integer | Yes | — | `1` to `2,147,483,647` |
| `received_quantity` | integer | Yes | — | `0` to `ordered_quantity` |
| `rejected_quantity` | integer | Yes | — | `0` to `received_quantity` |

The accepted quantity is derived as `received_quantity - rejected_quantity`.

## `data/raw/shipments.csv`

One row represents one shipment associated with a purchase order. The primary
key is `shipment_id`. Multiple shipments may reference the same purchase order.

| Field | Type | Required | Key / relationship | Valid values and rules |
|---|---|---:|---|---|
| `shipment_id` | string, max 50 chars | Yes | PK | Pattern `^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$` |
| `purchase_order_id` | string, max 50 chars | Yes | FK → `purchase_orders.purchase_order_id` | Must exist in `purchase_orders.csv` |
| `dispatch_date` | date | Yes | — | On or after the referenced purchase order's `order_date` |
| `delivery_date` | date | No | — | Required only for `delivered`; on or after `dispatch_date` |
| `shipping_cost` | decimal(12,2) | Yes | — | `0.00` to `9,999,999,999.99` |
| `shipment_status` | enum string | Yes | — | One of `pending`, `in_transit`, `delivered`, `delayed`, `cancelled` |

For `pending`, `in_transit`, `delayed`, or `cancelled` shipments,
`delivery_date` may be null. A cancelled shipment cannot have status
`delivered` without a source-data correction.

## `data/raw/demand_history.csv`

One row represents daily demand for one product at one warehouse. The composite
primary key is (`product_id`, `warehouse_id`, `demand_date`).

| Field | Type | Required | Key / relationship | Valid values and rules |
|---|---|---:|---|---|
| `product_id` | string, max 50 chars | Yes | Composite PK; shared product key | Must use the canonical product ID |
| `warehouse_id` | string, max 50 chars | Yes | Composite PK; shared warehouse key | Must use the canonical warehouse ID |
| `demand_date` | date | Yes | Composite PK | ISO date; not later than the dataset extraction date |
| `demand_quantity` | integer | Yes | — | `0` to `2,147,483,647` |
| `fulfilled_quantity` | integer | Yes | — | `0` to `demand_quantity` |

Unfulfilled demand is derived as `demand_quantity - fulfilled_quantity`. The
fill rate is derived as `fulfilled_quantity / demand_quantity`; when demand is
zero, the fill rate is undefined rather than zero.

## Relationship and integrity summary

| Parent key | Child key | Cardinality | Integrity rule |
|---|---|---|---|
| `suppliers.supplier_id` | `purchase_orders.supplier_id` | One-to-many | Every purchase order must reference an existing supplier |
| `purchase_orders.purchase_order_id` | `shipments.purchase_order_id` | One-to-many | Every shipment must reference an existing purchase order |
| Canonical `product_id` | Inventory, purchase orders, demand history | One-to-many | The same product ID must identify the same product everywhere |
| Canonical `warehouse_id` | Inventory, purchase orders, demand history | One-to-many | The same warehouse ID must identify the same location everywhere |

Cross-field validation must enforce all stated date ordering and quantity
constraints before records are loaded into the database.

## Cleaning and missing-value policy

The Day 4 cleaning pipeline follows these rules and never invents identifiers,
dates, quantities, costs, rates, or other critical business values:

| Column group | Missing-value rule | Normalization and invalid-record rule |
|---|---|---|
| Primary and foreign-key IDs | Never imputed; missing values are rejected | Leading/trailing whitespace is removed, but case and internal characters are preserved; invalid formats are rejected |
| Supplier name | Never imputed; missing or blank values are rejected | Leading/trailing whitespace is removed; internal text is preserved |
| Required dates | Never imputed; missing or unparseable values are rejected | Valid values are normalized to `YYYY-MM-DD` |
| Shipment `delivery_date` | May be missing for `pending`, `in_transit`, `delayed`, or `cancelled`; required for `delivered` | A supplied invalid date or a date before dispatch is rejected |
| Quantities and lead time | Never imputed; missing, nonnumeric, or fractional values are rejected | Converted to integers only after validation; range and cross-column failures are rejected |
| Costs, scores, and rates | Never imputed; missing or nonnumeric values are rejected | Converted to numeric values; documented ranges are enforced |
| Shipment status | Never imputed | Trimmed, lowercased, and spaces/hyphens normalized to underscores; unknown categories are rejected |

Exact duplicate rows are collapsed to one record and counted in the cleaning
report. Rows sharing a primary key but containing conflicting business values
are quarantined rather than silently choosing one version. Foreign-key orphans
are also quarantined. Every invalid output retains `_source_row_number` and an
`invalid_reason` in `data/processed/<dataset>_invalid.csv`.
