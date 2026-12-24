"""Load validated processed CSVs into PostgreSQL in one transaction."""

from io import StringIO

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Connection

from database.connection import create_db_engine
from src.data_loader import DATASET_SCHEMAS
from src.data_validation import load_processed_datasets, validate_datasets


def build_master_tables(datasets: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Derive required master rows from the available synthetic business keys."""
    inventory = datasets["inventory"]
    products = sorted(set().union(*(
        set(frame["product_id"]) for frame in datasets.values() if "product_id" in frame
    )))
    warehouses = sorted(set().union(*(
        set(frame["warehouse_id"]) for frame in datasets.values() if "warehouse_id" in frame
    )))
    latest_cost = (
        inventory.sort_values(["snapshot_date", "warehouse_id"])
        .drop_duplicates("product_id", keep="last")
        .set_index("product_id")["unit_cost"]
    )
    peak_stock = (
        inventory.groupby(["warehouse_id", "snapshot_date"])["quantity_on_hand"]
        .sum().groupby(level=0).max()
    )
    return {
        "products": pd.DataFrame({
            "product_id": products,
            "product_name": products,
            "category": "Unclassified",
            "standard_unit_cost": [latest_cost.get(key, 0) for key in products],
        }),
        "warehouses": pd.DataFrame({
            "warehouse_id": warehouses,
            "warehouse_name": warehouses,
            "location": "Unknown",
            "capacity_units": [max(1, peak_stock.get(key, 0)) for key in warehouses],
        }),
    }


def load_table(
    connection: Connection, table: str, frame: pd.DataFrame, key: tuple[str, ...]
) -> int:
    """Bulk stage rows and insert previously unseen primary keys."""
    # Table and column identifiers are defined by the application schemas.
    columns = ", ".join(frame.columns)
    conflict_key = ", ".join(key)
    connection.exec_driver_sql(
        f"CREATE TEMP TABLE stage_{table} (LIKE public.{table} INCLUDING DEFAULTS) "
        "ON COMMIT DROP"
    )
    payload = StringIO()
    frame.to_csv(payload, index=False, header=False, date_format="%Y-%m-%d")
    payload.seek(0)
    with connection.connection.driver_connection.cursor() as cursor:
        cursor.copy_expert(
            f"COPY stage_{table} ({columns}) FROM STDIN WITH (FORMAT CSV)", payload
        )
    return connection.exec_driver_sql(
        f"INSERT INTO public.{table} ({columns}) SELECT {columns} FROM stage_{table} "
        f"ON CONFLICT ({conflict_key}) DO NOTHING"
    ).rowcount


def main() -> None:
    datasets = load_processed_datasets()
    outcome = validate_datasets(datasets)
    if not outcome.is_valid:
        raise ValueError(f"Ingestion blocked by {len(outcome.issues):,} validation issues.")

    masters = build_master_tables(datasets)
    tables = [
        (name, frame, (frame.columns[0],)) for name, frame in masters.items()
    ]
    for name in ("suppliers", "purchase_orders", "shipments", "inventory", "demand_history"):
        schema = DATASET_SCHEMAS[name]
        table = "inventory_snapshots" if name == "inventory" else name
        tables.append((table, datasets[name][list(schema.required_columns)], schema.primary_key))

    counts = []
    samples = {}
    engine = create_db_engine()
    try:
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(72002607)"))
            for table, frame, key in tables:
                inserted = load_table(connection, table, frame, key)
                total = connection.exec_driver_sql(f"SELECT count(*) FROM public.{table}").scalar_one()
                if total != len(frame):
                    raise ValueError(f"{table}: expected {len(frame):,} rows, found {total:,}")
                counts.append((table, len(frame), inserted, total))
            samples["order and shipment"] = connection.execute(text("""
                SELECT po.purchase_order_id, s.supplier_name, p.product_name,
                       w.warehouse_name, sh.shipment_id
                FROM public.purchase_orders po
                JOIN public.suppliers s USING (supplier_id)
                JOIN public.products p USING (product_id)
                JOIN public.warehouses w USING (warehouse_id)
                JOIN public.shipments sh USING (purchase_order_id)
                ORDER BY po.purchase_order_id, sh.shipment_id LIMIT 1
            """)).one()
            samples["inventory and demand"] = connection.execute(text("""
                SELECT i.product_id, i.warehouse_id, i.snapshot_date,
                       i.quantity_on_hand, d.demand_quantity
                FROM public.inventory_snapshots i
                JOIN public.demand_history d
                  ON (i.product_id, i.warehouse_id, i.snapshot_date) =
                     (d.product_id, d.warehouse_id, d.demand_date)
                ORDER BY i.product_id, i.warehouse_id, i.snapshot_date LIMIT 1
            """)).one()
    finally:
        engine.dispose()

    print(pd.DataFrame(counts, columns=["table", "expected", "inserted", "database"]).to_string(index=False))
    for label, row in samples.items():
        print(f"{label}: {dict(row._mapping)}")


if __name__ == "__main__":
    main()
