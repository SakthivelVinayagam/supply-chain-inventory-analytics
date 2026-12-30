import pandas as pd
import pytest

from src.analytics.inventory_exceptions import inventory_exceptions


def test_inventory_exception_scenarios():
    ids = ["out", "low", "excess", "slow", "both", "healthy", "unknown"]
    stock = pd.DataFrame({
        "product_id": ids, "warehouse_id": ["W1"] * 6 + ["W2"],
        "snapshot_date": "2025-01-05",
        "quantity_on_hand": [0, 4, 31, 10, 31, 20, 31], "unit_cost": 3,
    })
    demand = stock.iloc[:6][["product_id", "warehouse_id"]].assign(
        demand_date="2025-01-05", demand_quantity=[4, 4, 20, 0, 1, 4]
    )
    future = demand.iloc[[3]].assign(demand_date="2025-01-06", demand_quantity=100)
    demand = pd.concat([demand, future])
    products = pd.DataFrame({"product_id": ids, "category": ["Parts"] * 6 + ["Tools"]})
    thresholds = dict(minimum_units=5, maximum_units=30, slow_coverage_days=20)
    report = inventory_exceptions(stock, demand, products, **thresholds).set_index("product_id")
    assert report["risk"].to_dict() == {
        "both": "high", "out": "high", "excess": "medium", "low": "medium",
        "unknown": "medium", "slow": "low",
    }
    assert report.loc["out", "out_of_stock"]
    assert report.loc["low", "low_stock"]
    assert report.loc["both", "slow_moving"]
    assert report.loc["both", "excess_capital"] == 3
    assert report.loc["excess", "days_of_coverage"] == pytest.approx(1.55)
    assert pd.isna(report.loc["slow", "days_of_coverage"])
    assert not report.loc["unknown", "slow_moving"]
    filtered = inventory_exceptions(
        stock, demand, products, **thresholds,
        warehouse_ids=["W1"], categories=["Parts"], product_ids=["low", "unknown"],
    )
    assert filtered["product_id"].tolist() == ["low"]
    with pytest.raises(ValueError, match="thresholds"):
        inventory_exceptions(stock, demand, products, minimum_units=40, maximum_units=30)
