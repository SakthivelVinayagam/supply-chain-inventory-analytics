"""Generate deterministic synthetic supply-chain datasets.

The generator writes the five CSV files defined in ``docs/data_dictionary.md``
to ``data/raw``. Running it repeatedly produces identical output because all
randomness comes from a NumPy generator initialized with ``RANDOM_SEED``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


RANDOM_SEED = 42
NUMBER_OF_PRODUCTS = 200
NUMBER_OF_SUPPLIERS = 30
NUMBER_OF_WAREHOUSES = 5
NUMBER_OF_PURCHASE_ORDERS = 3_000
START_DATE = pd.Timestamp("2025-01-01")
END_DATE = pd.Timestamp("2025-12-31")
RAW_DATA_DIRECTORY = Path(__file__).resolve().parent / "raw"


def generate_suppliers(rng: np.random.Generator) -> pd.DataFrame:
    """Create supplier lead-time, quality, and delivery attributes."""
    supplier_ids = [f"SUP-{number:03d}" for number in range(1, NUMBER_OF_SUPPLIERS + 1)]
    quality_scores = np.round(rng.uniform(72.0, 99.5, NUMBER_OF_SUPPLIERS), 2)
    defect_rates = np.round(
        np.clip((100.0 - quality_scores) / 450.0 + rng.uniform(0.001, 0.015, NUMBER_OF_SUPPLIERS), 0, 1),
        6,
    )
    on_time_rates = np.round(rng.uniform(0.72, 0.99, NUMBER_OF_SUPPLIERS), 6)

    return pd.DataFrame(
        {
            "supplier_id": supplier_ids,
            "supplier_name": [f"Supplier {number:02d}" for number in range(1, NUMBER_OF_SUPPLIERS + 1)],
            "contracted_lead_time_days": rng.integers(5, 46, NUMBER_OF_SUPPLIERS),
            "quality_score": quality_scores,
            "defect_rate": defect_rates,
            "on_time_delivery_rate": on_time_rates,
        }
    )


def generate_purchase_orders(
    rng: np.random.Generator,
    suppliers: pd.DataFrame,
    product_ids: np.ndarray,
    warehouse_ids: np.ndarray,
) -> tuple[pd.DataFrame, np.ndarray]:
    """Create purchase orders and return their supplier defect rates."""
    supplier_indexes = rng.integers(0, len(suppliers), NUMBER_OF_PURCHASE_ORDERS)
    order_dates = START_DATE + pd.to_timedelta(
        rng.integers(0, (END_DATE - START_DATE).days - 29, NUMBER_OF_PURCHASE_ORDERS),
        unit="D",
    )
    lead_times = suppliers.iloc[supplier_indexes]["contracted_lead_time_days"].to_numpy()
    expected_dates = order_dates + pd.to_timedelta(lead_times, unit="D")
    ordered_quantities = rng.integers(50, 1_501, NUMBER_OF_PURCHASE_ORDERS)

    outcome_draw = rng.random(NUMBER_OF_PURCHASE_ORDERS)
    receipt_ratios = np.ones(NUMBER_OF_PURCHASE_ORDERS)
    partial_mask = (outcome_draw >= 0.68) & (outcome_draw < 0.90)
    no_receipt_mask = outcome_draw >= 0.90
    receipt_ratios[partial_mask] = rng.uniform(0.35, 0.95, partial_mask.sum())
    receipt_ratios[no_receipt_mask] = 0.0
    received_quantities = np.floor(ordered_quantities * receipt_ratios).astype(int)

    supplier_defect_rates = suppliers.iloc[supplier_indexes]["defect_rate"].to_numpy()
    rejection_rates = np.clip(
        supplier_defect_rates * rng.uniform(0.5, 2.5, NUMBER_OF_PURCHASE_ORDERS),
        0,
        0.25,
    )
    rejected_quantities = np.floor(received_quantities * rejection_rates).astype(int)

    purchase_orders = pd.DataFrame(
        {
            "purchase_order_id": [
                f"PO-{number:06d}" for number in range(1, NUMBER_OF_PURCHASE_ORDERS + 1)
            ],
            "supplier_id": suppliers.iloc[supplier_indexes]["supplier_id"].to_numpy(),
            "product_id": rng.choice(product_ids, NUMBER_OF_PURCHASE_ORDERS),
            "warehouse_id": rng.choice(warehouse_ids, NUMBER_OF_PURCHASE_ORDERS),
            "order_date": order_dates,
            "expected_delivery_date": expected_dates,
            "ordered_quantity": ordered_quantities,
            "received_quantity": received_quantities,
            "rejected_quantity": rejected_quantities,
        }
    )
    return purchase_orders, supplier_defect_rates


def generate_shipments(
    rng: np.random.Generator,
    purchase_orders: pd.DataFrame,
) -> pd.DataFrame:
    """Create one shipment per purchase order, including late deliveries."""
    count = len(purchase_orders)
    order_dates = purchase_orders["order_date"]
    expected_dates = purchase_orders["expected_delivery_date"]
    dispatch_dates = order_dates + pd.to_timedelta(rng.integers(0, 6, count), unit="D")

    statuses = np.full(count, "delivered", dtype=object)
    no_receipt_mask = purchase_orders["received_quantity"].to_numpy() == 0
    unresolved_draw = rng.random(no_receipt_mask.sum())
    unresolved_statuses = np.full(no_receipt_mask.sum(), "delayed", dtype=object)
    unresolved_statuses[(unresolved_draw >= 0.55) & (unresolved_draw < 0.85)] = "cancelled"
    unresolved_statuses[unresolved_draw >= 0.85] = "in_transit"
    statuses[no_receipt_mask] = unresolved_statuses

    transit_days = np.maximum((expected_dates - dispatch_dates).dt.days.to_numpy(), 1)
    delivery_offsets = transit_days + rng.integers(-2, 4, count)
    delivery_offsets = np.maximum(delivery_offsets, 1)

    delivered_mask = statuses == "delivered"
    forced_late_indexes = np.flatnonzero(delivered_mask)[: max(1, delivered_mask.sum() // 8)]
    delivery_offsets[forced_late_indexes] = (
        transit_days[forced_late_indexes] + rng.integers(2, 11, len(forced_late_indexes))
    )

    delivery_dates = pd.Series(pd.NaT, index=np.arange(count), dtype="datetime64[ns]")
    delivery_dates.loc[delivered_mask] = (
        dispatch_dates[delivered_mask]
        + pd.to_timedelta(delivery_offsets[delivered_mask], unit="D")
    ).to_numpy()

    shipping_costs = np.round(
        18.0 + purchase_orders["ordered_quantity"].to_numpy() * rng.uniform(0.08, 0.42, count),
        2,
    )

    return pd.DataFrame(
        {
            "shipment_id": [f"SHP-{number:06d}" for number in range(1, count + 1)],
            "purchase_order_id": purchase_orders["purchase_order_id"],
            "dispatch_date": dispatch_dates,
            "delivery_date": delivery_dates,
            "shipping_cost": shipping_costs,
            "shipment_status": statuses,
        }
    )


def generate_daily_demand(
    rng: np.random.Generator,
    product_ids: np.ndarray,
    warehouse_ids: np.ndarray,
    dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """Create daily demand with explicit partial-fulfillment shortages."""
    product_base_demand = rng.uniform(4.0, 45.0, len(product_ids))
    warehouse_factors = rng.uniform(0.75, 1.30, len(warehouse_ids))
    day_of_year = dates.dayofyear.to_numpy()
    seasonality = 1.0 + 0.22 * np.sin(2 * np.pi * (day_of_year - 30) / 365.0)
    weekend_factor = np.where(dates.dayofweek.to_numpy() >= 5, 0.82, 1.0)

    expected_demand = (
        np.repeat(product_base_demand, len(warehouse_ids) * len(dates))
        * np.tile(np.repeat(warehouse_factors, len(dates)), len(product_ids))
        * np.tile(seasonality * weekend_factor, len(product_ids) * len(warehouse_ids))
    )
    demand_quantities = rng.poisson(np.maximum(expected_demand, 0.1)).astype(int)

    fulfilled_quantities = demand_quantities.copy()
    shortage_mask = (rng.random(len(demand_quantities)) < 0.115) & (demand_quantities > 0)
    fulfillment_ratios = rng.uniform(0.25, 0.92, shortage_mask.sum())
    fulfilled_quantities[shortage_mask] = np.floor(
        demand_quantities[shortage_mask] * fulfillment_ratios
    ).astype(int)

    return pd.DataFrame(
        {
            "product_id": np.repeat(product_ids, len(warehouse_ids) * len(dates)),
            "warehouse_id": np.tile(np.repeat(warehouse_ids, len(dates)), len(product_ids)),
            "demand_date": np.tile(dates, len(product_ids) * len(warehouse_ids)),
            "demand_quantity": demand_quantities,
            "fulfilled_quantity": fulfilled_quantities,
        }
    )


def generate_inventory_snapshots(
    rng: np.random.Generator,
    product_ids: np.ndarray,
    warehouse_ids: np.ndarray,
    dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """Create daily stock snapshots containing shortages and excess stock."""
    combination_count = len(product_ids) * len(warehouse_ids)
    target_stock = rng.integers(80, 650, combination_count)
    unit_cost_by_product = np.round(rng.uniform(2.5, 950.0, len(product_ids)), 2)

    targets = np.repeat(target_stock, len(dates))
    quantities = np.maximum(
        0,
        np.round(targets * rng.lognormal(mean=-0.05, sigma=0.38, size=len(targets))),
    ).astype(int)

    scenario_draw = rng.random(len(quantities))
    shortage_mask = scenario_draw < 0.08
    excess_mask = (scenario_draw >= 0.08) & (scenario_draw < 0.16)
    quantities[shortage_mask] = np.floor(
        targets[shortage_mask] * rng.uniform(0.0, 0.20, shortage_mask.sum())
    ).astype(int)
    quantities[excess_mask] = np.ceil(
        targets[excess_mask] * rng.uniform(2.5, 5.0, excess_mask.sum())
    ).astype(int)

    return pd.DataFrame(
        {
            "product_id": np.repeat(product_ids, len(warehouse_ids) * len(dates)),
            "warehouse_id": np.tile(np.repeat(warehouse_ids, len(dates)), len(product_ids)),
            "snapshot_date": np.tile(dates, len(product_ids) * len(warehouse_ids)),
            "quantity_on_hand": quantities,
            "unit_cost": np.repeat(unit_cost_by_product, len(warehouse_ids) * len(dates)),
        }
    )


def validate_datasets(datasets: dict[str, pd.DataFrame]) -> None:
    """Raise an assertion error if counts or relationships are invalid."""
    suppliers = datasets["suppliers"]
    purchase_orders = datasets["purchase_orders"]
    shipments = datasets["shipments"]
    demand = datasets["demand_history"]
    inventory = datasets["inventory"]
    expected_daily_rows = NUMBER_OF_PRODUCTS * NUMBER_OF_WAREHOUSES * 365

    assert len(suppliers) == NUMBER_OF_SUPPLIERS
    assert len(purchase_orders) == NUMBER_OF_PURCHASE_ORDERS
    assert len(shipments) == NUMBER_OF_PURCHASE_ORDERS
    assert len(demand) == expected_daily_rows
    assert len(inventory) == expected_daily_rows

    assert suppliers["supplier_id"].is_unique
    assert purchase_orders["purchase_order_id"].is_unique
    assert shipments["shipment_id"].is_unique
    assert not demand.duplicated(["product_id", "warehouse_id", "demand_date"]).any()
    assert not inventory.duplicated(["product_id", "warehouse_id", "snapshot_date"]).any()

    assert set(purchase_orders["supplier_id"]).issubset(set(suppliers["supplier_id"]))
    assert set(shipments["purchase_order_id"]).issubset(set(purchase_orders["purchase_order_id"]))
    assert set(purchase_orders["product_id"]).issubset(set(demand["product_id"]))
    assert set(purchase_orders["warehouse_id"]).issubset(set(demand["warehouse_id"]))
    assert set(demand["product_id"]) == set(inventory["product_id"])
    assert set(demand["warehouse_id"]) == set(inventory["warehouse_id"])

    assert (purchase_orders["expected_delivery_date"] >= purchase_orders["order_date"]).all()
    assert (purchase_orders["received_quantity"] <= purchase_orders["ordered_quantity"]).all()
    assert (purchase_orders["rejected_quantity"] <= purchase_orders["received_quantity"]).all()
    assert (demand["fulfilled_quantity"] <= demand["demand_quantity"]).all()
    assert (inventory["quantity_on_hand"] >= 0).all()

    shipment_orders = shipments.merge(
        purchase_orders[["purchase_order_id", "order_date", "expected_delivery_date"]],
        on="purchase_order_id",
        validate="many_to_one",
    )
    assert (shipment_orders["dispatch_date"] >= shipment_orders["order_date"]).all()
    delivered = shipment_orders["shipment_status"].eq("delivered")
    assert shipment_orders.loc[delivered, "delivery_date"].notna().all()
    assert (
        shipment_orders.loc[delivered, "delivery_date"]
        >= shipment_orders.loc[delivered, "dispatch_date"]
    ).all()
    shipment_receipts = shipments.merge(
        purchase_orders[["purchase_order_id", "received_quantity"]],
        on="purchase_order_id",
        validate="one_to_one",
    )
    assert (shipment_receipts.loc[delivered, "received_quantity"] > 0).all()
    assert (shipment_receipts.loc[~delivered, "received_quantity"] == 0).all()

    assert (demand["fulfilled_quantity"] < demand["demand_quantity"]).any()
    assert (purchase_orders["received_quantity"] < purchase_orders["ordered_quantity"]).any()
    assert (purchase_orders["rejected_quantity"] > 0).any()
    assert shipment_orders["shipment_status"].eq("delayed").any()
    assert (inventory["quantity_on_hand"] == 0).any()
    assert (inventory["quantity_on_hand"] >= 1_500).any()
    assert (
        shipment_orders.loc[delivered, "delivery_date"]
        > shipment_orders.loc[delivered, "expected_delivery_date"]
    ).any()


def write_datasets(datasets: dict[str, pd.DataFrame]) -> None:
    """Write datasets to the raw-data directory using ISO date strings."""
    RAW_DATA_DIRECTORY.mkdir(parents=True, exist_ok=True)
    date_columns = {
        "purchase_orders": ["order_date", "expected_delivery_date"],
        "shipments": ["dispatch_date", "delivery_date"],
        "demand_history": ["demand_date"],
        "inventory": ["snapshot_date"],
    }

    for name, dataframe in datasets.items():
        export_frame = dataframe.copy()
        for column in date_columns.get(name, []):
            export_frame[column] = export_frame[column].dt.strftime("%Y-%m-%d")
        export_frame.to_csv(RAW_DATA_DIRECTORY / f"{name}.csv", index=False)


def main() -> None:
    """Generate, validate, export, and summarize all synthetic datasets."""
    rng = np.random.default_rng(RANDOM_SEED)
    product_ids = np.array([f"PRD-{number:04d}" for number in range(1, NUMBER_OF_PRODUCTS + 1)])
    warehouse_ids = np.array([f"WH-{number:02d}" for number in range(1, NUMBER_OF_WAREHOUSES + 1)])
    dates = pd.date_range(START_DATE, END_DATE, freq="D")

    suppliers = generate_suppliers(rng)
    purchase_orders, _ = generate_purchase_orders(rng, suppliers, product_ids, warehouse_ids)
    shipments = generate_shipments(rng, purchase_orders)
    demand_history = generate_daily_demand(rng, product_ids, warehouse_ids, dates)
    inventory = generate_inventory_snapshots(rng, product_ids, warehouse_ids, dates)

    datasets = {
        "suppliers": suppliers,
        "purchase_orders": purchase_orders,
        "shipments": shipments,
        "demand_history": demand_history,
        "inventory": inventory,
    }
    validate_datasets(datasets)
    write_datasets(datasets)

    print(f"Synthetic data generated with seed {RANDOM_SEED}:")
    for name, dataframe in datasets.items():
        print(f"  {name}.csv: {len(dataframe):,} records")


if __name__ == "__main__":
    main()
