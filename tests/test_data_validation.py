"""Unit tests for supply-chain data validation."""

from __future__ import annotations

import pandas as pd
import pytest

from src.data_validation import validate_datasets, write_validation_reports


@pytest.fixture
def valid_datasets() -> dict[str, pd.DataFrame]:
    """Return the smallest fully related valid dataset collection."""
    return {
        "suppliers": pd.DataFrame(
            {
                "supplier_id": ["SUP-001"],
                "supplier_name": ["Supplier One"],
                "contracted_lead_time_days": [10],
                "quality_score": [95.0],
                "defect_rate": [0.01],
                "on_time_delivery_rate": [0.98],
            }
        ),
        "purchase_orders": pd.DataFrame(
            {
                "purchase_order_id": ["PO-001"],
                "supplier_id": ["SUP-001"],
                "product_id": ["PRD-001"],
                "warehouse_id": ["WH-01"],
                "order_date": [pd.Timestamp("2025-01-01")],
                "expected_delivery_date": [pd.Timestamp("2025-01-11")],
                "ordered_quantity": [100],
                "received_quantity": [98],
                "rejected_quantity": [2],
            }
        ),
        "shipments": pd.DataFrame(
            {
                "shipment_id": ["SHP-001"],
                "purchase_order_id": ["PO-001"],
                "dispatch_date": [pd.Timestamp("2025-01-02")],
                "delivery_date": [pd.Timestamp("2025-01-10")],
                "shipping_cost": [25.0],
                "shipment_status": ["delivered"],
            }
        ),
        "demand_history": pd.DataFrame(
            {
                "product_id": ["PRD-001"],
                "warehouse_id": ["WH-01"],
                "demand_date": [pd.Timestamp("2025-01-01")],
                "demand_quantity": [20],
                "fulfilled_quantity": [18],
            }
        ),
        "inventory": pd.DataFrame(
            {
                "product_id": ["PRD-001"],
                "warehouse_id": ["WH-01"],
                "snapshot_date": [pd.Timestamp("2025-01-01")],
                "quantity_on_hand": [80],
                "unit_cost": [12.5],
            }
        ),
    }


def issue_rules(datasets: dict[str, pd.DataFrame]) -> set[str]:
    """Return the rule names produced for a test dataset collection."""
    return set(validate_datasets(datasets).issues["rule"])


def test_valid_records_pass_all_rules(valid_datasets: dict[str, pd.DataFrame]) -> None:
    outcome = validate_datasets(valid_datasets)

    assert outcome.is_valid
    assert outcome.issues.empty
    assert set(outcome.quality_report["status"]) == {"PASS"}


def test_mandatory_and_unique_id_failures(valid_datasets: dict[str, pd.DataFrame]) -> None:
    duplicate = valid_datasets["suppliers"].iloc[[0]].copy()
    duplicate.loc[:, "supplier_name"] = pd.NA
    valid_datasets["suppliers"] = pd.concat(
        [valid_datasets["suppliers"], duplicate], ignore_index=True
    )

    rules = issue_rules(valid_datasets)

    assert "mandatory_field" in rules
    assert "unique_key" in rules


@pytest.mark.parametrize(
    ("dataset_name", "column"),
    [
        ("purchase_orders", "ordered_quantity"),
        ("shipments", "shipping_cost"),
        ("demand_history", "demand_quantity"),
        ("inventory", "quantity_on_hand"),
    ],
)
def test_negative_business_values_are_rejected(
    valid_datasets: dict[str, pd.DataFrame],
    dataset_name: str,
    column: str,
) -> None:
    valid_datasets[dataset_name].loc[0, column] = -1

    assert "nonnegative_value" in issue_rules(valid_datasets)


def test_purchase_order_quantity_rules(valid_datasets: dict[str, pd.DataFrame]) -> None:
    purchase_orders = valid_datasets["purchase_orders"]
    purchase_orders.loc[0, "received_quantity"] = 120
    purchase_orders.loc[0, "rejected_quantity"] = 125

    rules = issue_rules(valid_datasets)

    assert "received_not_over_ordered" in rules
    assert "rejected_not_over_received" in rules


def test_purchase_order_and_shipment_date_sequences(
    valid_datasets: dict[str, pd.DataFrame],
) -> None:
    valid_datasets["purchase_orders"].loc[0, "expected_delivery_date"] = pd.Timestamp(
        "2024-12-31"
    )
    valid_datasets["shipments"].loc[0, "dispatch_date"] = pd.Timestamp("2024-12-30")
    valid_datasets["shipments"].loc[0, "delivery_date"] = pd.Timestamp("2024-12-29")

    rules = issue_rules(valid_datasets)

    assert "purchase_order_date_sequence" in rules
    assert "shipment_order_date_sequence" in rules
    assert "shipment_date_sequence" in rules


def test_shipment_status_consistency(valid_datasets: dict[str, pd.DataFrame]) -> None:
    shipments = valid_datasets["shipments"]
    shipments.loc[0, "shipment_status"] = "in_transit"

    assert "status_date_consistency" in issue_rules(valid_datasets)

    shipments.loc[0, "shipment_status"] = "delivered"
    shipments.loc[0, "delivery_date"] = pd.NaT

    assert "delivered_requires_date" in issue_rules(valid_datasets)


def test_foreign_key_failures(valid_datasets: dict[str, pd.DataFrame]) -> None:
    valid_datasets["purchase_orders"].loc[0, "supplier_id"] = "SUP-MISSING"
    valid_datasets["shipments"].loc[0, "purchase_order_id"] = "PO-MISSING"

    rules = issue_rules(valid_datasets)

    assert "supplier_foreign_key" in rules
    assert "purchase_order_foreign_key" in rules


def test_quality_report_and_failure_log_are_written(
    valid_datasets: dict[str, pd.DataFrame],
    tmp_path,
) -> None:
    valid_datasets["inventory"].loc[0, "unit_cost"] = -5
    outcome = validate_datasets(valid_datasets)

    write_validation_reports(outcome, tmp_path)

    quality_report = pd.read_csv(tmp_path / "data_quality_report.csv")
    failures = pd.read_csv(tmp_path / "validation_failures.csv")
    log_text = (tmp_path / "data_validation.log").read_text(encoding="utf-8")
    assert quality_report.loc[quality_report["dataset"].eq("inventory"), "status"].item() == "FAIL"
    assert "nonnegative_value" in set(failures["rule"])
    assert "nonnegative_value" in log_text
