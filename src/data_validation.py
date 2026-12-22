"""Validate cleaned supply-chain datasets and produce quality reports."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import pandas as pd

from src.data_loader import DATASET_SCHEMAS


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROCESSED_DIRECTORY = PROJECT_ROOT / "data" / "processed"
DEFAULT_REPORT_DIRECTORY = PROJECT_ROOT / "reports"
ALLOWED_SHIPMENT_STATUSES = {
    "pending",
    "in_transit",
    "delivered",
    "delayed",
    "cancelled",
}
ISSUE_COLUMNS = ("dataset", "row_number", "field", "rule", "message")


@dataclass(frozen=True)
class ValidationOutcome:
    """Detailed validation failures and per-dataset quality metrics."""

    issues: pd.DataFrame
    quality_report: pd.DataFrame

    @property
    def is_valid(self) -> bool:
        """Return whether no validation failures were found."""
        return self.issues.empty


def load_processed_datasets(
    processed_directory: Path | str = DEFAULT_PROCESSED_DIRECTORY,
) -> dict[str, pd.DataFrame]:
    """Load the five cleaned datasets with declared date columns parsed."""
    directory = Path(processed_directory)
    datasets: dict[str, pd.DataFrame] = {}

    for dataset_name, schema in DATASET_SCHEMAS.items():
        file_path = directory / f"{dataset_name}.csv"
        if not file_path.is_file():
            raise FileNotFoundError(f"Processed dataset does not exist: {file_path}")
        datasets[dataset_name] = pd.read_csv(
            file_path,
            parse_dates=list(schema.date_columns),
        )
    return datasets


def _missing_mask(series: pd.Series) -> pd.Series:
    """Find null values and blank text values."""
    missing = series.isna()
    if pd.api.types.is_object_dtype(series.dtype) or isinstance(series.dtype, pd.StringDtype):
        missing |= series.astype("string").str.strip().eq("").fillna(False)
    return missing


def _append_issues(
    issue_frames: list[pd.DataFrame],
    dataset_name: str,
    dataframe: pd.DataFrame,
    mask: pd.Series,
    field: str,
    rule: str,
    message: str,
) -> None:
    """Append one vectorized group of row-level issues."""
    selected = mask.fillna(False)
    if not selected.any():
        return
    row_numbers = (
        dataframe.loc[selected, "_source_row_number"]
        if "_source_row_number" in dataframe
        else dataframe.index[selected] + 2
    )
    issue_frames.append(
        pd.DataFrame(
            {
                "dataset": dataset_name,
                "row_number": row_numbers.to_numpy(),
                "field": field,
                "rule": rule,
                "message": message,
            }
        )
    )


def _validate_structure_and_mandatory_fields(
    datasets: dict[str, pd.DataFrame],
    issue_frames: list[pd.DataFrame],
) -> set[str]:
    """Check dataset presence, required columns, mandatory values, and keys."""
    structurally_valid: set[str] = set()
    for dataset_name, schema in DATASET_SCHEMAS.items():
        if dataset_name not in datasets:
            issue_frames.append(
                pd.DataFrame(
                    [[dataset_name, 0, "*", "missing_dataset", "required dataset is missing"]],
                    columns=ISSUE_COLUMNS,
                )
            )
            continue

        dataframe = datasets[dataset_name]
        missing_columns = [
            column for column in schema.required_columns if column not in dataframe.columns
        ]
        if missing_columns:
            issue_frames.append(
                pd.DataFrame(
                    [
                        [
                            dataset_name,
                            0,
                            column,
                            "missing_column",
                            f"required column '{column}' is missing",
                        ]
                        for column in missing_columns
                    ],
                    columns=ISSUE_COLUMNS,
                )
            )
            continue

        structurally_valid.add(dataset_name)
        for column in schema.required_columns:
            if dataset_name == "shipments" and column == "delivery_date":
                continue
            _append_issues(
                issue_frames,
                dataset_name,
                dataframe,
                _missing_mask(dataframe[column]),
                column,
                "mandatory_field",
                f"{column} is mandatory",
            )

        duplicate_mask = dataframe.duplicated(list(schema.primary_key), keep=False)
        _append_issues(
            issue_frames,
            dataset_name,
            dataframe,
            duplicate_mask,
            ",".join(schema.primary_key),
            "unique_key",
            "primary key must be unique",
        )
    return structurally_valid


def _validate_nonnegative_values(
    datasets: dict[str, pd.DataFrame],
    valid_names: set[str],
    issue_frames: list[pd.DataFrame],
) -> None:
    """Reject negative quantities, costs, demand, scores, and rates."""
    nonnegative_fields = {
        "suppliers": (
            "contracted_lead_time_days",
            "quality_score",
            "defect_rate",
            "on_time_delivery_rate",
        ),
        "purchase_orders": (
            "ordered_quantity",
            "received_quantity",
            "rejected_quantity",
        ),
        "shipments": ("shipping_cost",),
        "demand_history": ("demand_quantity", "fulfilled_quantity"),
        "inventory": ("quantity_on_hand", "unit_cost"),
    }
    for dataset_name, columns in nonnegative_fields.items():
        if dataset_name not in valid_names:
            continue
        dataframe = datasets[dataset_name]
        for column in columns:
            numeric = pd.to_numeric(dataframe[column], errors="coerce")
            _append_issues(
                issue_frames,
                dataset_name,
                dataframe,
                numeric.lt(0),
                column,
                "nonnegative_value",
                f"{column} cannot be negative",
            )


def _validate_purchase_orders(
    dataframe: pd.DataFrame,
    issue_frames: list[pd.DataFrame],
) -> None:
    """Validate ordered, received, rejected, and expected-date sequences."""
    ordered = pd.to_numeric(dataframe["ordered_quantity"], errors="coerce")
    received = pd.to_numeric(dataframe["received_quantity"], errors="coerce")
    rejected = pd.to_numeric(dataframe["rejected_quantity"], errors="coerce")
    order_dates = pd.to_datetime(dataframe["order_date"], errors="coerce")
    expected_dates = pd.to_datetime(dataframe["expected_delivery_date"], errors="coerce")

    _append_issues(
        issue_frames,
        "purchase_orders",
        dataframe,
        ordered.lt(1),
        "ordered_quantity",
        "positive_order_quantity",
        "ordered_quantity must be at least 1",
    )
    _append_issues(
        issue_frames,
        "purchase_orders",
        dataframe,
        received.gt(ordered),
        "received_quantity",
        "received_not_over_ordered",
        "received_quantity cannot exceed ordered_quantity",
    )
    _append_issues(
        issue_frames,
        "purchase_orders",
        dataframe,
        rejected.gt(received),
        "rejected_quantity",
        "rejected_not_over_received",
        "rejected_quantity cannot exceed received_quantity",
    )
    _append_issues(
        issue_frames,
        "purchase_orders",
        dataframe,
        expected_dates.lt(order_dates),
        "expected_delivery_date",
        "purchase_order_date_sequence",
        "expected_delivery_date cannot precede order_date",
    )


def _validate_demand(
    dataframe: pd.DataFrame,
    issue_frames: list[pd.DataFrame],
) -> None:
    """Ensure fulfilled demand does not exceed requested demand."""
    demand = pd.to_numeric(dataframe["demand_quantity"], errors="coerce")
    fulfilled = pd.to_numeric(dataframe["fulfilled_quantity"], errors="coerce")
    _append_issues(
        issue_frames,
        "demand_history",
        dataframe,
        fulfilled.gt(demand),
        "fulfilled_quantity",
        "fulfilled_not_over_demand",
        "fulfilled_quantity cannot exceed demand_quantity",
    )


def _validate_shipments(
    dataframe: pd.DataFrame,
    issue_frames: list[pd.DataFrame],
) -> None:
    """Validate shipment categories and internal date/status consistency."""
    statuses = dataframe["shipment_status"].astype("string")
    dispatch_dates = pd.to_datetime(dataframe["dispatch_date"], errors="coerce")
    delivery_dates = pd.to_datetime(dataframe["delivery_date"], errors="coerce")
    delivered = statuses.eq("delivered")

    _append_issues(
        issue_frames,
        "shipments",
        dataframe,
        statuses.notna() & ~statuses.isin(ALLOWED_SHIPMENT_STATUSES),
        "shipment_status",
        "allowed_shipment_status",
        "shipment_status is not recognized",
    )
    _append_issues(
        issue_frames,
        "shipments",
        dataframe,
        delivered & delivery_dates.isna(),
        "delivery_date",
        "delivered_requires_date",
        "delivered shipments require delivery_date",
    )
    _append_issues(
        issue_frames,
        "shipments",
        dataframe,
        ~delivered & delivery_dates.notna(),
        "delivery_date",
        "status_date_consistency",
        "only delivered shipments may have delivery_date",
    )
    _append_issues(
        issue_frames,
        "shipments",
        dataframe,
        delivery_dates.notna() & delivery_dates.lt(dispatch_dates),
        "delivery_date",
        "shipment_date_sequence",
        "delivery_date cannot precede dispatch_date",
    )


def _validate_foreign_keys_and_cross_file_dates(
    datasets: dict[str, pd.DataFrame],
    valid_names: set[str],
    issue_frames: list[pd.DataFrame],
) -> None:
    """Validate declared foreign keys, business keys, and shipment order dates."""
    if {"suppliers", "purchase_orders"} <= valid_names:
        suppliers = set(datasets["suppliers"]["supplier_id"].dropna())
        purchase_orders = datasets["purchase_orders"]
        _append_issues(
            issue_frames,
            "purchase_orders",
            purchase_orders,
            ~purchase_orders["supplier_id"].isin(suppliers),
            "supplier_id",
            "supplier_foreign_key",
            "supplier_id does not reference suppliers",
        )

    if {"purchase_orders", "shipments"} <= valid_names:
        purchase_orders = datasets["purchase_orders"]
        shipments = datasets["shipments"]
        purchase_order_ids = set(purchase_orders["purchase_order_id"].dropna())
        _append_issues(
            issue_frames,
            "shipments",
            shipments,
            ~shipments["purchase_order_id"].isin(purchase_order_ids),
            "purchase_order_id",
            "purchase_order_foreign_key",
            "purchase_order_id does not reference purchase_orders",
        )

        order_dates = purchase_orders.set_index("purchase_order_id")["order_date"]
        referenced_order_dates = pd.to_datetime(
            shipments["purchase_order_id"].map(order_dates), errors="coerce"
        )
        dispatch_dates = pd.to_datetime(shipments["dispatch_date"], errors="coerce")
        _append_issues(
            issue_frames,
            "shipments",
            shipments,
            referenced_order_dates.notna() & dispatch_dates.lt(referenced_order_dates),
            "dispatch_date",
            "shipment_order_date_sequence",
            "dispatch_date cannot precede the purchase order date",
        )

    if {"purchase_orders", "demand_history", "inventory"} <= valid_names:
        purchase_orders = datasets["purchase_orders"]
        demand_pairs = set(
            zip(
                datasets["demand_history"]["product_id"],
                datasets["demand_history"]["warehouse_id"],
            )
        )
        inventory_pairs = set(
            zip(
                datasets["inventory"]["product_id"],
                datasets["inventory"]["warehouse_id"],
            )
        )
        order_pairs = pd.Series(
            list(zip(purchase_orders["product_id"], purchase_orders["warehouse_id"])),
            index=purchase_orders.index,
        )
        _append_issues(
            issue_frames,
            "purchase_orders",
            purchase_orders,
            ~order_pairs.isin(demand_pairs),
            "product_id,warehouse_id",
            "demand_business_key",
            "product and warehouse pair is absent from demand_history",
        )
        _append_issues(
            issue_frames,
            "purchase_orders",
            purchase_orders,
            ~order_pairs.isin(inventory_pairs),
            "product_id,warehouse_id",
            "inventory_business_key",
            "product and warehouse pair is absent from inventory",
        )


def _build_quality_report(
    datasets: dict[str, pd.DataFrame],
    issues: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize issue counts, invalid records, and pass rates."""
    rows: list[dict[str, int | float | str]] = []
    for dataset_name in DATASET_SCHEMAS:
        record_count = len(datasets.get(dataset_name, pd.DataFrame()))
        dataset_issues = issues.loc[issues["dataset"].eq(dataset_name)]
        invalid_rows = dataset_issues.loc[dataset_issues["row_number"].gt(0), "row_number"].nunique()
        valid_records = max(record_count - invalid_rows, 0)
        pass_rate = 100.0 if record_count == 0 and dataset_issues.empty else (
            round(valid_records / record_count * 100, 2) if record_count else 0.0
        )
        rows.append(
            {
                "dataset": dataset_name,
                "record_count": record_count,
                "valid_record_count": valid_records,
                "invalid_record_count": invalid_rows,
                "issue_count": len(dataset_issues),
                "pass_rate_percent": pass_rate,
                "status": "PASS" if dataset_issues.empty else "FAIL",
            }
        )
    return pd.DataFrame(rows)


def validate_datasets(datasets: dict[str, pd.DataFrame]) -> ValidationOutcome:
    """Run all validation rules and return detailed and summarized results."""
    issue_frames: list[pd.DataFrame] = []
    valid_names = _validate_structure_and_mandatory_fields(datasets, issue_frames)
    _validate_nonnegative_values(datasets, valid_names, issue_frames)

    if "purchase_orders" in valid_names:
        _validate_purchase_orders(datasets["purchase_orders"], issue_frames)
    if "demand_history" in valid_names:
        _validate_demand(datasets["demand_history"], issue_frames)
    if "shipments" in valid_names:
        _validate_shipments(datasets["shipments"], issue_frames)

    _validate_foreign_keys_and_cross_file_dates(datasets, valid_names, issue_frames)
    issues = (
        pd.concat(issue_frames, ignore_index=True)
        if issue_frames
        else pd.DataFrame(columns=ISSUE_COLUMNS)
    )
    quality_report = _build_quality_report(datasets, issues)
    return ValidationOutcome(issues=issues, quality_report=quality_report)


def _validation_logger(log_path: Path) -> logging.Logger:
    """Create a dedicated file logger without accumulating handlers."""
    logger = logging.getLogger("supply_chain_data_validation")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)
    handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.addHandler(handler)
    return logger


def write_validation_reports(
    outcome: ValidationOutcome,
    report_directory: Path | str = DEFAULT_REPORT_DIRECTORY,
) -> None:
    """Write quality metrics, detailed failures, and a validation log."""
    directory = Path(report_directory)
    directory.mkdir(parents=True, exist_ok=True)
    outcome.quality_report.to_csv(directory / "data_quality_report.csv", index=False)
    outcome.issues.to_csv(directory / "validation_failures.csv", index=False)

    logger = _validation_logger(directory / "data_validation.log")
    if outcome.is_valid:
        logger.info("Validation completed successfully with no failures")
    else:
        logger.error("Validation completed with %d failure(s)", len(outcome.issues))
        for issue in outcome.issues.itertuples(index=False):
            logger.warning(
                "dataset=%s row=%s field=%s rule=%s message=%s",
                issue.dataset,
                issue.row_number,
                issue.field,
                issue.rule,
                issue.message,
            )


def main() -> None:
    """Validate processed datasets and generate reports."""
    datasets = load_processed_datasets()
    outcome = validate_datasets(datasets)
    write_validation_reports(outcome)
    print(outcome.quality_report.to_string(index=False))
    print(f"Validation failures: {len(outcome.issues):,}")


if __name__ == "__main__":
    main()
