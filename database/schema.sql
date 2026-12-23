BEGIN;

CREATE TABLE IF NOT EXISTS products (
    product_id VARCHAR(50) PRIMARY KEY,
    product_name VARCHAR(150) NOT NULL,
    category VARCHAR(100) NOT NULL,
    standard_unit_cost NUMERIC(12, 2) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_products_name UNIQUE (product_name),
    CONSTRAINT chk_products_id_not_blank CHECK (BTRIM(product_id) <> ''),
    CONSTRAINT chk_products_name_not_blank CHECK (BTRIM(product_name) <> ''),
    CONSTRAINT chk_products_category_not_blank CHECK (BTRIM(category) <> ''),
    CONSTRAINT chk_products_unit_cost_nonnegative CHECK (standard_unit_cost >= 0)
);

CREATE TABLE IF NOT EXISTS warehouses (
    warehouse_id VARCHAR(50) PRIMARY KEY,
    warehouse_name VARCHAR(150) NOT NULL,
    location VARCHAR(200) NOT NULL,
    capacity_units INTEGER NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_warehouses_name UNIQUE (warehouse_name),
    CONSTRAINT chk_warehouses_id_not_blank CHECK (BTRIM(warehouse_id) <> ''),
    CONSTRAINT chk_warehouses_name_not_blank CHECK (BTRIM(warehouse_name) <> ''),
    CONSTRAINT chk_warehouses_location_not_blank CHECK (BTRIM(location) <> ''),
    CONSTRAINT chk_warehouses_capacity_positive CHECK (capacity_units > 0)
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id VARCHAR(50) PRIMARY KEY,
    supplier_name VARCHAR(150) NOT NULL,
    contracted_lead_time_days INTEGER NOT NULL,
    quality_score NUMERIC(5, 2) NOT NULL,
    defect_rate NUMERIC(7, 6) NOT NULL,
    on_time_delivery_rate NUMERIC(7, 6) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_suppliers_name UNIQUE (supplier_name),
    CONSTRAINT chk_suppliers_id_not_blank CHECK (BTRIM(supplier_id) <> ''),
    CONSTRAINT chk_suppliers_name_not_blank CHECK (BTRIM(supplier_name) <> ''),
    CONSTRAINT chk_suppliers_lead_time CHECK (contracted_lead_time_days BETWEEN 0 AND 365),
    CONSTRAINT chk_suppliers_quality_score CHECK (quality_score BETWEEN 0 AND 100),
    CONSTRAINT chk_suppliers_defect_rate CHECK (defect_rate BETWEEN 0 AND 1),
    CONSTRAINT chk_suppliers_on_time_rate CHECK (on_time_delivery_rate BETWEEN 0 AND 1)
);

CREATE TABLE IF NOT EXISTS inventory_snapshots (
    product_id VARCHAR(50) NOT NULL,
    warehouse_id VARCHAR(50) NOT NULL,
    snapshot_date DATE NOT NULL,
    quantity_on_hand INTEGER NOT NULL,
    unit_cost NUMERIC(12, 2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_inventory_snapshots PRIMARY KEY (product_id, warehouse_id, snapshot_date),
    CONSTRAINT fk_inventory_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_inventory_warehouse FOREIGN KEY (warehouse_id)
        REFERENCES warehouses (warehouse_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_inventory_quantity_nonnegative CHECK (quantity_on_hand >= 0),
    CONSTRAINT chk_inventory_unit_cost_nonnegative CHECK (unit_cost >= 0)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    purchase_order_id VARCHAR(50) PRIMARY KEY,
    supplier_id VARCHAR(50) NOT NULL,
    product_id VARCHAR(50) NOT NULL,
    warehouse_id VARCHAR(50) NOT NULL,
    order_date DATE NOT NULL,
    expected_delivery_date DATE NOT NULL,
    ordered_quantity INTEGER NOT NULL,
    received_quantity INTEGER NOT NULL DEFAULT 0,
    rejected_quantity INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_orders_supplier FOREIGN KEY (supplier_id)
        REFERENCES suppliers (supplier_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_orders_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_orders_warehouse FOREIGN KEY (warehouse_id)
        REFERENCES warehouses (warehouse_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_orders_id_not_blank CHECK (BTRIM(purchase_order_id) <> ''),
    CONSTRAINT chk_orders_date_sequence CHECK (expected_delivery_date >= order_date),
    CONSTRAINT chk_orders_ordered_positive CHECK (ordered_quantity > 0),
    CONSTRAINT chk_orders_received_range CHECK (
        received_quantity >= 0 AND received_quantity <= ordered_quantity
    ),
    CONSTRAINT chk_orders_rejected_range CHECK (
        rejected_quantity >= 0 AND rejected_quantity <= received_quantity
    )
);

CREATE TABLE IF NOT EXISTS shipments (
    shipment_id VARCHAR(50) PRIMARY KEY,
    purchase_order_id VARCHAR(50) NOT NULL,
    dispatch_date DATE NOT NULL,
    delivery_date DATE,
    shipping_cost NUMERIC(12, 2) NOT NULL,
    shipment_status VARCHAR(20) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_shipments_order FOREIGN KEY (purchase_order_id)
        REFERENCES purchase_orders (purchase_order_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_shipments_id_not_blank CHECK (BTRIM(shipment_id) <> ''),
    CONSTRAINT chk_shipments_cost_nonnegative CHECK (shipping_cost >= 0),
    CONSTRAINT chk_shipments_status CHECK (
        shipment_status IN ('pending', 'in_transit', 'delivered', 'delayed', 'cancelled')
    ),
    CONSTRAINT chk_shipments_date_sequence CHECK (
        delivery_date IS NULL OR delivery_date >= dispatch_date
    ),
    CONSTRAINT chk_shipments_status_date_consistency CHECK (
        (shipment_status = 'delivered' AND delivery_date IS NOT NULL)
        OR (shipment_status <> 'delivered' AND delivery_date IS NULL)
    )
);

CREATE TABLE IF NOT EXISTS demand_history (
    product_id VARCHAR(50) NOT NULL,
    warehouse_id VARCHAR(50) NOT NULL,
    demand_date DATE NOT NULL,
    demand_quantity INTEGER NOT NULL,
    fulfilled_quantity INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_demand_history PRIMARY KEY (product_id, warehouse_id, demand_date),
    CONSTRAINT fk_demand_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_demand_warehouse FOREIGN KEY (warehouse_id)
        REFERENCES warehouses (warehouse_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_demand_quantity_nonnegative CHECK (demand_quantity >= 0),
    CONSTRAINT chk_demand_fulfilled_range CHECK (
        fulfilled_quantity >= 0 AND fulfilled_quantity <= demand_quantity
    )
);

COMMIT;
