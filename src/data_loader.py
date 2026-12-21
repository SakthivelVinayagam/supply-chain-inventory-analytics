"""Load raw supply-chain CSV files after structural checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIRECTORY = PROJECT_ROOT / "data" / "raw"


class DataLoadError(ValueError):
    """Raised when a source dataset is missing or structurally invalid."""


@dataclass(frozen=True)
class DatasetSchema:
    """Structural and type metadata required by the cleaning pipeline."""

    required_columns: tuple[str, ...]
    primary_key: tuple[str, ...]
    string_columns: tuple[str, ...]
    date_columns: tuple[str, ...]
    integer_columns: tuple[str, ...]
    decimal_columns: tuple[str, ...]


DATASET_SCHEMAS: dict[str, DatasetSchema] = {
    "suppliers": DatasetSchema(
        required_columns=(
            "supplier_id",
            "supplier_name",
            "contracted_lead_time_days",
            "quality_score",
            "defect_rate",
            "on_time_delivery_rate",
        ),
        primary_key=("supplier_id",),
        string_columns=("supplier_id", "supplier_name"),
        date_columns=(),
        integer_columns=("contracted_lead_time_days",),
        decimal_columns=("quality_score", "defect_rate", "on_time_delivery_rate"),
    ),
    "purchase_orders": DatasetSchema(
        required_columns=(
            "purchase_order_id",
            "supplier_id",
            "product_id",
            "warehouse_id",
            "order_date",
            "expected_delivery_date",
            "ordered_quantity",
            "received_quantity",
            "rejected_quantity",
        ),
        primary_key=("purchase_order_id",),
        string_columns=("purchase_order_id", "supplier_id", "product_id", "warehouse_id"),
        date_columns=("order_date", "expected_delivery_date"),
        integer_columns=("ordered_quantity", "received_quantity", "rejected_quantity"),
        decimal_columns=(),
    ),
    "shipments": DatasetSchema(
        required_columns=(
            "shipment_id",
            "purchase_order_id",
            "dispatch_date",
            "delivery_date",
            "shipping_cost",
            "shipment_status",
        ),
        primary_key=("shipment_id",),
        string_columns=("shipment_id", "purchase_order_id", "shipment_status"),
        date_columns=("dispatch_date", "delivery_date"),
        integer_columns=(),
        decimal_columns=("shipping_cost",),
    ),
    "demand_history": DatasetSchema(
        required_columns=(
            "product_id",
            "warehouse_id",
            "demand_date",
            "demand_quantity",
            "fulfilled_quantity",
        ),
        primary_key=("product_id", "warehouse_id", "demand_date"),
        string_columns=("product_id", "warehouse_id"),
        date_columns=("demand_date",),
        integer_columns=("demand_quantity", "fulfilled_quantity"),
        decimal_columns=(),
    ),
    "inventory": DatasetSchema(
        required_columns=(
            "product_id",
            "warehouse_id",
            "snapshot_date",
            "quantity_on_hand",
            "unit_cost",
        ),
        primary_key=("product_id", "warehouse_id", "snapshot_date"),
        string_columns=("product_id", "warehouse_id"),
        date_columns=("snapshot_date",),
        integer_columns=("quantity_on_hand",),
        decimal_columns=("unit_cost",),
    ),
}


def validate_source_file(file_path: Path, schema: DatasetSchema) -> None:
    """Check that a CSV exists, is nonempty, and contains required columns."""
    if not file_path.exists():
        raise DataLoadError(f"Required source file does not exist: {file_path}")
    if not file_path.is_file():
        raise DataLoadError(f"Source path is not a file: {file_path}")
    if file_path.stat().st_size == 0:
        raise DataLoadError(f"Source file is empty: {file_path}")

    try:
        header = pd.read_csv(file_path, nrows=0, encoding="utf-8")
    except (UnicodeDecodeError, pd.errors.ParserError, OSError) as error:
        raise DataLoadError(f"Could not read CSV header from {file_path}: {error}") from error

    duplicate_columns = header.columns[header.columns.duplicated()].tolist()
    if duplicate_columns:
        raise DataLoadError(
            f"Source file {file_path} contains duplicate columns: {duplicate_columns}"
        )

    missing_columns = sorted(set(schema.required_columns) - set(header.columns))
    if missing_columns:
        raise DataLoadError(
            f"Source file {file_path} is missing required columns: {missing_columns}"
        )


def load_dataset(
    dataset_name: str,
    raw_directory: Path | str = DEFAULT_RAW_DIRECTORY,
) -> pd.DataFrame:
    """Load one named dataset as strings so cleaning controls all conversions."""
    if dataset_name not in DATASET_SCHEMAS:
        valid_names = ", ".join(DATASET_SCHEMAS)
        raise DataLoadError(f"Unknown dataset '{dataset_name}'. Expected one of: {valid_names}")

    directory = Path(raw_directory)
    file_path = directory / f"{dataset_name}.csv"
    schema = DATASET_SCHEMAS[dataset_name]
    validate_source_file(file_path, schema)

    try:
        dataframe = pd.read_csv(
            file_path,
            dtype="string",
            keep_default_na=True,
            na_values=["", "NA", "N/A", "NULL", "null", "None"],
            encoding="utf-8",
        )
    except (UnicodeDecodeError, pd.errors.ParserError, OSError) as error:
        raise DataLoadError(f"Could not load {file_path}: {error}") from error

    if dataframe.empty:
        raise DataLoadError(f"Source file contains a header but no records: {file_path}")

    dataframe.insert(0, "_source_row_number", dataframe.index + 2)
    return dataframe


def load_all_datasets(
    raw_directory: Path | str = DEFAULT_RAW_DIRECTORY,
) -> dict[str, pd.DataFrame]:
    """Load all expected raw datasets after validating every file."""
    return {
        dataset_name: load_dataset(dataset_name, raw_directory)
        for dataset_name in DATASET_SCHEMAS
    }
