"""Inventory KPIs for validated snapshot, demand, and product records."""

from dataclasses import dataclass
from typing import Sequence

import pandas as pd


@dataclass(frozen=True)
class InventoryMetrics:
    total_units: int
    inventory_value: float
    average_inventory_value: float | None
    cost_of_goods_sold: float
    inventory_turnover: float | None
    days_inventory_outstanding: float | None
    stockout_rate: float | None
    availability: float | None


def calculate_inventory_metrics(
    snapshots: pd.DataFrame,
    demand: pd.DataFrame,
    products: pd.DataFrame,
    *,
    start_date: str | pd.Timestamp,
    end_date: str | pd.Timestamp,
    categories: Sequence[str] | None = None,
    warehouse_ids: Sequence[str] | None = None,
) -> InventoryMetrics:
    """Calculate KPIs over an inclusive calendar period without mutating inputs.

    Products must contain product_id, category, and standard_unit_cost.
    Rates are proportions. Undefined ratios or averages are returned as None.
    """
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    if pd.isna(start) or pd.isna(end) or end < start:
        raise ValueError("Provide a valid start and end date in calendar order.")
    if products["product_id"].duplicated().any():
        raise ValueError("Product master IDs must be unique.")
    master = products.set_index("product_id")

    def filter_period(frame: pd.DataFrame, date_column: str) -> pd.DataFrame:
        dates = pd.to_datetime(frame[date_column], errors="raise").dt.normalize()
        mask = dates.between(start, end)
        if warehouse_ids is not None:
            mask &= frame["warehouse_id"].isin(warehouse_ids)
        if not frame.loc[mask, "product_id"].isin(master.index).all():
            raise ValueError("A selected record references a missing product master.")
        if categories is not None:
            mask &= frame["product_id"].map(master["category"]).isin(categories)
        return frame.loc[mask].assign(**{date_column: dates.loc[mask]})

    inventory = filter_period(snapshots, "snapshot_date")
    fulfilled = filter_period(demand, "demand_date")
    inventory["snapshot_value"] = (
        inventory["quantity_on_hand"] * inventory["unit_cost"]
    )
    latest = inventory.sort_values("snapshot_date").drop_duplicates(
        ["product_id", "warehouse_id"], keep="last"
    )
    daily_value = inventory.groupby("snapshot_date")["snapshot_value"].sum()
    average_value = float(daily_value.mean()) if not daily_value.empty else None
    sales = fulfilled.loc[fulfilled["fulfilled_quantity"].gt(0)]
    costs = pd.to_numeric(
        sales["product_id"].map(master["standard_unit_cost"]), errors="raise"
    )
    if costs.isna().any() or costs.lt(0).any() or costs.eq(float("inf")).any():
        raise ValueError("Fulfilled demand requires finite, nonnegative product costs.")
    cogs = float((sales["fulfilled_quantity"] * costs).sum())
    turnover = cogs / average_value if average_value else None
    period_days = (end - start).days + 1
    dio = period_days * average_value / cogs if turnover else None
    stockout_rate = (
        float(inventory["quantity_on_hand"].eq(0).mean()) if not inventory.empty else None
    )

    return InventoryMetrics(
        total_units=int(latest["quantity_on_hand"].sum()),
        inventory_value=float(latest["snapshot_value"].sum()),
        average_inventory_value=average_value,
        cost_of_goods_sold=cogs,
        inventory_turnover=turnover,
        days_inventory_outstanding=dio,
        stockout_rate=stockout_rate,
        availability=1 - stockout_rate if stockout_rate is not None else None,
    )
