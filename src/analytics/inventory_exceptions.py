"""Classify stock exceptions and export a filtered inventory report."""

import argparse
from pathlib import Path
from typing import Sequence

import pandas as pd

from src.data_loader import PROJECT_ROOT


def inventory_exceptions(
    snapshots: pd.DataFrame,
    demand: pd.DataFrame,
    products: pd.DataFrame,
    *,
    minimum_units: int = 50,
    maximum_units: int = 1500,
    lookback_days: int = 30,
    slow_coverage_days: int = 90,
    warehouse_ids: Sequence[str] | None = None,
    product_ids: Sequence[str] | None = None,
    categories: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Return exception rows from validated snapshots, demand, and product data."""
    if not 0 <= minimum_units <= maximum_units:
        raise ValueError("Stock thresholds must satisfy 0 <= minimum <= maximum.")
    if lookback_days <= 0 or slow_coverage_days <= 0:
        raise ValueError("Lookback and slow-coverage periods must be positive.")

    keys = ["product_id", "warehouse_id"]
    stock = snapshots.assign(snapshot_date=pd.to_datetime(snapshots["snapshot_date"]))
    stock = stock.sort_values("snapshot_date").drop_duplicates(keys, keep="last")
    stock = stock.merge(products[["product_id", "category"]], on="product_id",
                        how="left", validate="many_to_one")
    if stock["category"].isna().any():
        raise ValueError("Every snapshot product needs a category in the product master.")
    for column, selected in (
        ("warehouse_id", warehouse_ids), ("product_id", product_ids), ("category", categories)
    ):
        if selected is not None:
            stock = stock.loc[stock[column].isin(selected)]

    history = demand[keys + ["demand_date", "demand_quantity"]].merge(
        stock[keys + ["snapshot_date"]], on=keys, validate="many_to_one"
    )
    age = (history["snapshot_date"] - pd.to_datetime(history["demand_date"])).dt.days
    recent = history.loc[age.between(0, lookback_days - 1)]
    daily_rate = recent.groupby(keys)["demand_quantity"].mean().rename("avg_daily_demand")
    report = stock.merge(daily_rate, on=keys, how="left", validate="one_to_one")
    units = report["quantity_on_hand"]
    rate = report["avg_daily_demand"]
    report["minimum_units"] = minimum_units
    report["maximum_units"] = maximum_units
    report["days_of_coverage"] = units / rate.where(rate.gt(0))
    report["excess_units"] = (units - maximum_units).clip(lower=0)
    report["excess_capital"] = (report["excess_units"] * report["unit_cost"]).round(2)
    report["out_of_stock"] = units.eq(0)
    report["low_stock"] = units.gt(0) & units.lt(minimum_units)
    report["excess_stock"] = units.gt(maximum_units)
    report["slow_moving"] = units.gt(0) & (
        rate.eq(0) | report["days_of_coverage"].ge(slow_coverage_days)
    )
    flags = ["out_of_stock", "low_stock", "excess_stock", "slow_moving"]
    report = report.loc[report[flags].any(axis=1)].copy()
    report["risk"] = "low"
    report.loc[report["low_stock"] | report["excess_stock"], "risk"] = "medium"
    report.loc[report["out_of_stock"] | (
        report["excess_stock"] & report["slow_moving"]
    ), "risk"] = "high"
    risk_order = {"high": 0, "medium": 1, "low": 2}
    return (
        report.assign(_risk_order=report["risk"].map(risk_order))
        .sort_values(["_risk_order", "warehouse_id", "product_id"])
        .drop(columns="_risk_order").reset_index(drop=True)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimum-units", type=int, default=50)
    parser.add_argument("--maximum-units", type=int, default=1500)
    parser.add_argument("--lookback-days", type=int, default=30)
    parser.add_argument("--slow-coverage-days", type=int, default=90)
    parser.add_argument("--warehouse", action="append")
    parser.add_argument("--product", action="append")
    parser.add_argument("--category", action="append")
    parser.add_argument("--products-csv", type=Path, help="Product IDs and categories")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "reports/inventory_report.csv")
    args = parser.parse_args()
    directory = PROJECT_ROOT / "data/processed"
    ids = {"product_id": "string", "warehouse_id": "string"}
    snapshots = pd.read_csv(directory / "inventory.csv", dtype=ids)
    demand = pd.read_csv(directory / "demand_history.csv", dtype=ids)
    products = (
        pd.read_csv(args.products_csv, dtype={"product_id": "string"})
        if args.products_csv else snapshots[["product_id"]].drop_duplicates().assign(
            category="Unclassified"
        )
    )
    report = inventory_exceptions(
        snapshots, demand, products,
        minimum_units=args.minimum_units, maximum_units=args.maximum_units,
        lookback_days=args.lookback_days, slow_coverage_days=args.slow_coverage_days,
        warehouse_ids=args.warehouse, product_ids=args.product, categories=args.category,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(args.output, index=False, date_format="%Y-%m-%d")
    print(f"Wrote {len(report):,} exceptions to {args.output}")


if __name__ == "__main__":
    main()
