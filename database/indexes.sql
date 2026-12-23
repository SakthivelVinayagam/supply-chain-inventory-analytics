BEGIN;

CREATE INDEX IF NOT EXISTS idx_products_category
    ON products (category);

CREATE INDEX IF NOT EXISTS idx_inventory_snapshot_date
    ON inventory_snapshots (snapshot_date);

CREATE INDEX IF NOT EXISTS idx_inventory_warehouse_date
    ON inventory_snapshots (warehouse_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_inventory_product_date
    ON inventory_snapshots (product_id, snapshot_date DESC);

CREATE INDEX IF NOT EXISTS idx_orders_supplier_order_date
    ON purchase_orders (supplier_id, order_date DESC);

CREATE INDEX IF NOT EXISTS idx_orders_product_warehouse
    ON purchase_orders (product_id, warehouse_id);

CREATE INDEX IF NOT EXISTS idx_orders_expected_delivery
    ON purchase_orders (expected_delivery_date);

CREATE INDEX IF NOT EXISTS idx_shipments_order
    ON shipments (purchase_order_id);

CREATE INDEX IF NOT EXISTS idx_shipments_status_dispatch
    ON shipments (shipment_status, dispatch_date DESC);

CREATE INDEX IF NOT EXISTS idx_shipments_delivery_date
    ON shipments (delivery_date)
    WHERE delivery_date IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_demand_date
    ON demand_history (demand_date);

CREATE INDEX IF NOT EXISTS idx_demand_warehouse_date
    ON demand_history (warehouse_id, demand_date DESC);

CREATE INDEX IF NOT EXISTS idx_demand_product_date
    ON demand_history (product_id, demand_date DESC);

COMMIT;
