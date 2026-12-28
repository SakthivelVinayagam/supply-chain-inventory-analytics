-- Run this script in one PostgreSQL session after Day 7 ingestion.
-- Current stock means the latest recorded snapshot for each product/warehouse.
-- Snapshot dates may differ across pairs. Missing snapshots are not zero stock.
BEGIN;

CREATE TEMP TABLE current_inventory ON COMMIT DROP AS
WITH settings AS (
    -- The source has no configured minimum. Adjust this demo threshold as needed.
    SELECT 50 AS minimum_units
), ranked_snapshots AS (
    SELECT i.*,
           ROW_NUMBER() OVER (
               PARTITION BY product_id, warehouse_id ORDER BY snapshot_date DESC
           ) AS snapshot_rank
    FROM public.inventory_snapshots AS i
)
SELECT i.product_id, p.product_name, p.category,
       i.warehouse_id, w.warehouse_name, i.snapshot_date,
       i.quantity_on_hand, i.unit_cost,
       i.quantity_on_hand * i.unit_cost AS inventory_value,
       settings.minimum_units
FROM ranked_snapshots AS i
JOIN public.products AS p USING (product_id)
JOIN public.warehouses AS w USING (warehouse_id)
CROSS JOIN settings
WHERE i.snapshot_rank = 1;

-- 1. Current stock and valuation at the snapshot's unit cost.
SELECT *
FROM current_inventory
ORDER BY product_id, warehouse_id;

-- 2. Stock exceptions. Zero stock is reported separately from positive low stock.
SELECT product_id, product_name, warehouse_id, warehouse_name, snapshot_date,
       quantity_on_hand, minimum_units,
       CASE WHEN quantity_on_hand = 0 THEN 'zero_stock'
            ELSE 'below_minimum' END AS stock_status
FROM current_inventory
WHERE quantity_on_hand = 0 OR quantity_on_hand < minimum_units
ORDER BY quantity_on_hand, product_id, warehouse_id;

-- 3. Totals by category and warehouse, without summing historical snapshots.
SELECT category, warehouse_id, warehouse_name,
       COUNT(*) AS product_count,
       SUM(quantity_on_hand) AS total_quantity,
       SUM(inventory_value) AS total_value
FROM current_inventory
GROUP BY category, warehouse_id, warehouse_name
ORDER BY category, warehouse_id;

COMMIT;
