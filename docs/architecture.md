# Supply Chain Inventory Analytics Architecture

## Database overview

The local PostgreSQL database is named `supply_chain_db`. The relational model
uses master tables for products, warehouses, and suppliers; transaction tables
for purchase orders and shipments; and time-series fact tables for inventory
snapshots and demand history.

```mermaid
erDiagram
    PRODUCTS ||--o{ INVENTORY_SNAPSHOTS : records
    WAREHOUSES ||--o{ INVENTORY_SNAPSHOTS : stores
    SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
    PRODUCTS ||--o{ PURCHASE_ORDERS : ordered_as
    WAREHOUSES ||--o{ PURCHASE_ORDERS : delivered_to
    PURCHASE_ORDERS ||--o{ SHIPMENTS : fulfilled_by
    PRODUCTS ||--o{ DEMAND_HISTORY : requested_as
    WAREHOUSES ||--o{ DEMAND_HISTORY : experiences

    PRODUCTS {
        varchar product_id PK
        varchar product_name UK
        varchar category
        numeric standard_unit_cost
        boolean is_active
    }
    WAREHOUSES {
        varchar warehouse_id PK
        varchar warehouse_name UK
        varchar location
        integer capacity_units
        boolean is_active
    }
    SUPPLIERS {
        varchar supplier_id PK
        varchar supplier_name UK
        integer contracted_lead_time_days
        numeric quality_score
        numeric defect_rate
        numeric on_time_delivery_rate
    }
    INVENTORY_SNAPSHOTS {
        varchar product_id PK,FK
        varchar warehouse_id PK,FK
        date snapshot_date PK
        integer quantity_on_hand
        numeric unit_cost
    }
    PURCHASE_ORDERS {
        varchar purchase_order_id PK
        varchar supplier_id FK
        varchar product_id FK
        varchar warehouse_id FK
        date order_date
        date expected_delivery_date
        integer ordered_quantity
        integer received_quantity
        integer rejected_quantity
    }
    SHIPMENTS {
        varchar shipment_id PK
        varchar purchase_order_id FK
        date dispatch_date
        date delivery_date
        numeric shipping_cost
        varchar shipment_status
    }
    DEMAND_HISTORY {
        varchar product_id PK,FK
        varchar warehouse_id PK,FK
        date demand_date PK
        integer demand_quantity
        integer fulfilled_quantity
    }
```

## Relationships

- A product has many inventory snapshots, purchase orders, and daily demand
  records.
- A warehouse has many inventory snapshots, inbound purchase orders, and daily
  demand records.
- A supplier has many purchase orders.
- A purchase order belongs to one supplier, product, and destination warehouse.
- A purchase order can have multiple shipments.
- Inventory and demand use composite primary keys consisting of product,
  warehouse, and date.
- Foreign keys use `ON UPDATE CASCADE` and `ON DELETE RESTRICT` so identifier
  corrections propagate while referenced business records cannot be deleted.

## Integrity rules

- IDs, names, categories, and locations cannot be blank.
- Costs, inventory, demand, received quantities, and rejected quantities cannot
  be negative.
- Received quantity cannot exceed ordered quantity; rejected quantity cannot
  exceed received quantity.
- Expected delivery cannot precede order date, and actual delivery cannot
  precede dispatch date.
- Shipment status is restricted to `pending`, `in_transit`, `delivered`,
  `delayed`, or `cancelled`. Only delivered shipments may have a delivery date.
- Supplier quality score is between 0 and 100; defect and on-time rates are
  proportions between 0 and 1.

## Index strategy

Primary and unique constraints automatically index entity identifiers. The
additional indexes in `database/indexes.sql` support common filtering and time
series access paths:

- Inventory by snapshot date, product/date, or warehouse/date.
- Purchase orders by supplier/date, product/warehouse, or expected date.
- Shipments by purchase order, status/dispatch date, or delivery date.
- Demand by date, product/date, or warehouse/date.
- Products by category.

## Local execution

With PostgreSQL running locally, create and initialize the database from the
repository root:

```powershell
createdb -U postgres -h localhost -p 5433 supply_chain_db
psql -U postgres -h localhost -p 5433 -d supply_chain_db -v ON_ERROR_STOP=1 -f database/schema.sql
psql -U postgres -h localhost -p 5433 -d supply_chain_db -v ON_ERROR_STOP=1 -f database/indexes.sql
```

Connection settings are read from a local `.env` copied from `.env.example`.
The `.env` file is ignored by Git and must contain the developer's own password.
Port `5433` is used by this project to avoid conflicts with other local
PostgreSQL instances that commonly bind to `5432`.

## Day 7 ingestion

With the schema and indexes installed and `.env` configured, run these
commands from the repository root with the virtual environment active:

```powershell
python data/generate_data.py
python -m src.data_cleaning
python -m src.data_validation
python -m database.load_data
python -m database.load_data
```

The loader independently gates ingestion on validation. It creates product
and warehouse masters before loading suppliers, orders, shipments, inventory,
and demand. Synthetic master names use their IDs. Category and location use
placeholders, product costs come from the latest available inventory snapshot
(zero if unavailable), and warehouse capacities use peak observed daily stock
with a minimum of one. These values are estimates, not master data.

A single transaction covers all seven tables and the verification queries.
Primary-key conflicts keep existing records, so the second run should insert
zero rows. Changed source values for existing keys are not updates. Count
mismatches and database errors abort the transaction. The loader displays
expected and actual counts and samples of the order/shipment and daily
inventory/demand joins.
