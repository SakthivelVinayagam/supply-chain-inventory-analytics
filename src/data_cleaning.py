"""Clean raw supply-chain datasets and quarantine invalid records."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

import numpy as np
import pandas as pd

from src.data_loader import (
    DATASET_SCHEMAS,
    DEFAULT_RAW_DIRECTORY,
    DatasetSchema,
    load_all_datasets,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROCESSED_DIRECTORY = PROJECT_ROOT / "data" / "processed"
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$")
SHIPMENT_STATUSES = {"pending", "in_transit", "delivered", "delayed", "cancelled"}


@dataclass
class CleaningResult:
    """Cleaned and rejected rows plus audit counts for one dataset."""

    cleaned: pd.DataFrame
    rejected: pd.DataFrame
    before_count: int
    exact_duplicates_removed: int


def _add_reason(reasons: pd.Series, mask: pd.Series, message: str) -> None:
    """Append one validation reason to each selected row."""
    selected = mask.fillna(False)
    reasons.loc[selected] = reasons.loc[selected].apply(
        lambda current: f"{current}; {message}" if current else message
    )


def _normalize_known_types(
    dataframe: pd.DataFrame,
    schema: DatasetSchema,
    reasons: pd.Series,
) -> pd.DataFrame:
    """Trim text and normalize declared dates, categories, and numbers."""
    normalized = dataframe.copy()

    for column in schema.string_columns:
        normalized[column] = normalized[column].astype("string").str.strip()
        normalized[column] = normalized[column].replace("", pd.NA)

    if "shipment_status" in normalized:
        normalized["shipment_status"] = (
            normalized["shipment_status"]
            .str.lower()
            .str.replace(r"[\s-]+", "_", regex=True)
        )

    for column in schema.date_columns:
        original = normalized[column]
        parsed = pd.to_datetime(original, errors="coerce", format="mixed")
        invalid = original.notna() & parsed.isna()
        _add_reason(reasons, invalid, f"invalid {column}")
        normalized[column] = parsed.dt.normalize()

    for column in (*schema.integer_columns, *schema.decimal_columns):
        original = normalized[column]
        parsed = pd.to_numeric(original, errors="coerce")
        invalid = original.notna() & parsed.isna()
        _add_reason(reasons, invalid, f"invalid numeric value in {column}")
        if column in schema.integer_columns:
            fractional = parsed.notna() & np.mod(parsed, 1).ne(0)
            _add_reason(reasons, fractional, f"non-integer value in {column}")
        normalized[column] = parsed

    return normalized


def _validate_required_values(
    dataframe: pd.DataFrame,
    dataset_name: str,
    reasons: pd.Series,
) -> None:
    """Apply the documented column-specific missing-value rules."""
    for column in DATASET_SCHEMAS[dataset_name].required_columns:
        if dataset_name == "shipments" and column == "delivery_date":
            delivered_missing = dataframe["shipment_status"].eq("delivered") & dataframe[
                column
            ].isna()
            _add_reason(reasons, delivered_missing, "delivery_date is required for delivered shipment")
            continue
        _add_reason(reasons, dataframe[column].isna(), f"missing required {column}")


def _validate_identifiers(dataframe: pd.DataFrame, schema: DatasetSchema, reasons: pd.Series) -> None:
    """Validate IDs without changing their case or business meaning."""
    identifier_columns = [
        column
        for column in schema.string_columns
        if column.endswith("_id")
    ]
    for column in identifier_columns:
        invalid = dataframe[column].notna() & ~dataframe[column].str.match(
            IDENTIFIER_PATTERN, na=False
        )
        _add_reason(reasons, invalid, f"invalid identifier format in {column}")


def _validate_dataset_rules(
    dataframe: pd.DataFrame,
    dataset_name: str,
    reasons: pd.Series,
) -> None:
    """Apply dataset-specific ranges and cross-field constraints."""
    if dataset_name == "suppliers":
        _add_reason(
            reasons,
            ~dataframe["contracted_lead_time_days"].between(0, 365),
            "contracted_lead_time_days outside 0..365",
        )
        _add_reason(reasons, ~dataframe["quality_score"].between(0, 100), "quality_score outside 0..100")
        _add_reason(reasons, ~dataframe["defect_rate"].between(0, 1), "defect_rate outside 0..1")
        _add_reason(
            reasons,
            ~dataframe["on_time_delivery_rate"].between(0, 1),
            "on_time_delivery_rate outside 0..1",
        )
    elif dataset_name == "purchase_orders":
        _add_reason(reasons, dataframe["ordered_quantity"].lt(1), "ordered_quantity must be at least 1")
        _add_reason(reasons, dataframe["received_quantity"].lt(0), "received_quantity must be nonnegative")
        _add_reason(reasons, dataframe["rejected_quantity"].lt(0), "rejected_quantity must be nonnegative")
        _add_reason(
            reasons,
            dataframe["received_quantity"].gt(dataframe["ordered_quantity"]),
            "received_quantity exceeds ordered_quantity",
        )
        _add_reason(
            reasons,
            dataframe["rejected_quantity"].gt(dataframe["received_quantity"]),
            "rejected_quantity exceeds received_quantity",
        )
        _add_reason(
            reasons,
            dataframe["expected_delivery_date"].lt(dataframe["order_date"]),
            "expected_delivery_date precedes order_date",
        )
    elif dataset_name == "shipments":
        _add_reason(reasons, dataframe["shipping_cost"].lt(0), "shipping_cost must be nonnegative")
        _add_reason(
            reasons,
            dataframe["shipment_status"].notna()
            & ~dataframe["shipment_status"].isin(SHIPMENT_STATUSES),
            "unknown shipment_status",
        )
        _add_reason(
            reasons,
            dataframe["delivery_date"].notna()
            & dataframe["delivery_date"].lt(dataframe["dispatch_date"]),
            "delivery_date precedes dispatch_date",
        )
    elif dataset_name == "demand_history":
        _add_reason(reasons, dataframe["demand_quantity"].lt(0), "demand_quantity must be nonnegative")
        _add_reason(reasons, dataframe["fulfilled_quantity"].lt(0), "fulfilled_quantity must be nonnegative")
        _add_reason(
            reasons,
            dataframe["fulfilled_quantity"].gt(dataframe["demand_quantity"]),
            "fulfilled_quantity exceeds demand_quantity",
        )
    elif dataset_name == "inventory":
        _add_reason(reasons, dataframe["quantity_on_hand"].lt(0), "quantity_on_hand must be nonnegative")
        _add_reason(reasons, dataframe["unit_cost"].lt(0), "unit_cost must be nonnegative")


def clean_dataset(dataframe: pd.DataFrame, dataset_name: str) -> CleaningResult:
    """Normalize one dataset and separate invalid records."""
    schema = DATASET_SCHEMAS[dataset_name]
    before_count = len(dataframe)
    reasons = pd.Series("", index=dataframe.index, dtype="string")
    normalized = _normalize_known_types(dataframe, schema, reasons)

    _validate_required_values(normalized, dataset_name, reasons)
    _validate_identifiers(normalized, schema, reasons)
    _validate_dataset_rules(normalized, dataset_name, reasons)

    exact_duplicate_mask = normalized.drop(columns=["_source_row_number"]).duplicated(keep="first")
    exact_duplicates_removed = int(exact_duplicate_mask.sum())
    normalized = normalized.loc[~exact_duplicate_mask].copy()
    reasons = reasons.loc[~exact_duplicate_mask].copy()

    conflicting_key_mask = normalized.duplicated(list(schema.primary_key), keep=False)
    _add_reason(reasons, conflicting_key_mask, "conflicting duplicate primary key")

    invalid_mask = reasons.ne("")
    rejected = normalized.loc[invalid_mask].copy()
    rejected["invalid_reason"] = reasons.loc[invalid_mask]
    cleaned = normalized.loc[~invalid_mask].copy()

    for column in schema.integer_columns:
        cleaned[column] = cleaned[column].astype("int64")
    for column in schema.decimal_columns:
        cleaned[column] = cleaned[column].astype("float64")

    return CleaningResult(
        cleaned=cleaned,
        rejected=rejected,
        before_count=before_count,
        exact_duplicates_removed=exact_duplicates_removed,
    )


def _quarantine_foreign_key_failures(
    child_result: CleaningResult,
    child_column: str,
    valid_parent_values: set[str],
    message: str,
) -> None:
    """Move child rows with missing parents from cleaned to rejected output."""
    invalid_mask = ~child_result.cleaned[child_column].isin(valid_parent_values)
    if not invalid_mask.any():
        return
    invalid_rows = child_result.cleaned.loc[invalid_mask].copy()
    invalid_rows["invalid_reason"] = message
    child_result.rejected = pd.concat(
        [child_result.rejected, invalid_rows], ignore_index=True
    )
    child_result.cleaned = child_result.cleaned.loc[~invalid_mask].copy()


def clean_all_datasets(
    raw_datasets: dict[str, pd.DataFrame],
) -> dict[str, CleaningResult]:
    """Clean all datasets and enforce cross-file foreign keys."""
    results = {
        dataset_name: clean_dataset(raw_datasets[dataset_name], dataset_name)
        for dataset_name in DATASET_SCHEMAS
    }

    _quarantine_foreign_key_failures(
        results["purchase_orders"],
        "supplier_id",
        set(results["suppliers"].cleaned["supplier_id"]),
        "supplier_id does not reference a valid supplier",
    )
    _quarantine_foreign_key_failures(
        results["shipments"],
        "purchase_order_id",
        set(results["purchase_orders"].cleaned["purchase_order_id"]),
        "purchase_order_id does not reference a valid purchase order",
    )
    return results


def export_cleaning_results(
    results: dict[str, CleaningResult],
    processed_directory: Path | str = DEFAULT_PROCESSED_DIRECTORY,
) -> pd.DataFrame:
    """Export cleaned data, rejected rows, and before/after audit counts."""
    output_directory = Path(processed_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    report_rows: list[dict[str, int | str]] = []

    for dataset_name, result in results.items():
        cleaned = result.cleaned.drop(columns=["_source_row_number"])
        rejected = result.rejected.copy()

        cleaned.to_csv(
            output_directory / f"{dataset_name}.csv",
            index=False,
            date_format="%Y-%m-%d",
        )
        rejected.to_csv(
            output_directory / f"{dataset_name}_invalid.csv",
            index=False,
            date_format="%Y-%m-%d",
        )
        report_rows.append(
            {
                "dataset": dataset_name,
                "before_count": result.before_count,
                "cleaned_count": len(result.cleaned),
                "invalid_count": len(result.rejected),
                "exact_duplicates_removed": result.exact_duplicates_removed,
            }
        )

    report = pd.DataFrame(report_rows)
    report.to_csv(output_directory / "cleaning_report.csv", index=False)
    return report


def main() -> None:
    """Load, clean, export, and report all raw datasets."""
    raw_datasets = load_all_datasets(DEFAULT_RAW_DIRECTORY)
    results = clean_all_datasets(raw_datasets)
    report = export_cleaning_results(results)
    print(report.to_string(index=False))


if __name__ == "__main__":
    main()
