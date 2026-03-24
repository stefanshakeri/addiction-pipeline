#!/usr/bin/env python3
"""Shared helpers for filesystem medallion loading."""

from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
import json
from pathlib import Path
import shutil
from typing import Any, Dict, Iterable, List, Literal, Optional
from uuid import uuid4

import pandas as pd


@dataclass(frozen=True)
class LoadConfig:
    """Configuration for medallion parquet loaders."""

    root_dir: str = "data"
    compression: Literal["snappy", "gzip", "brotli", "lz4", "zstd", None] = "snappy"
    overwrite: bool = False
    include_rejected: bool = True


def _to_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"expected dict or dataclass-like object, got {type(value)}")


def _to_record_list(records: Any) -> List[Dict[str, Any]]:
    if records is None:
        return []
    if not isinstance(records, list):
        raise TypeError(f"expected list of records, got {type(records)}")

    normalized: List[Dict[str, Any]] = []
    for record in records:
        if isinstance(record, dict):
            normalized.append(record)
            continue
        if is_dataclass(record) and not isinstance(record, type):
            normalized.append(asdict(record))
            continue
        raise TypeError(f"record must be dict or dataclass-like, got {type(record)}")

    return normalized


def extract_run_metadata(payload: Dict[str, Any]) -> Dict[str, str]:
    """Extract run metadata from payload dictionaries or nested metrics."""

    metrics_value = payload.get("metrics")
    metrics: Dict[str, Any] = metrics_value if isinstance(metrics_value, dict) else {}
    run_id = str(payload.get("run_id") or metrics.get("run_id") or uuid4())
    extracted_at = str(
        payload.get("extracted_at")
        or metrics.get("extracted_at")
        or datetime.now().astimezone().isoformat()
    )
    run_date = derive_run_date(extracted_at)
    return {"run_id": run_id, "extracted_at": extracted_at, "run_date": run_date}


def derive_run_date(extracted_at: Optional[str]) -> str:
    """Derive YYYY-MM-DD partition date from extracted_at timestamp."""

    if not extracted_at:
        return "unknown"

    candidate = extracted_at.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
        return parsed.date().isoformat()
    except ValueError:
        return "unknown"


def build_dataset_partition_path(
    config: LoadConfig,
    layer: str,
    dataset: str,
    run_date: str,
    run_id: str,
) -> Path:
    """Return partition path for layer/dataset/run."""

    return (
        Path(config.root_dir)
        / layer
        / dataset
        / f"run_date={run_date}"
        / f"run_id={run_id}"
    )


def prepare_partition_dir(partition_dir: Path, overwrite: bool) -> None:
    """Prepare target partition path with optional overwrite semantics."""

    if partition_dir.exists() and overwrite:
        shutil.rmtree(partition_dir)

    partition_dir.mkdir(parents=True, exist_ok=True)


def is_already_loaded(partition_dir: Path) -> bool:
    """Return True if partition already contains one or more parquet files."""

    return partition_dir.exists() and any(partition_dir.glob("*.parquet"))


def write_records_parquet(
    records: Iterable[Dict[str, Any]],
    partition_dir: Path,
    file_stem: str,
    compression: Literal["snappy", "gzip", "brotli", "lz4", "zstd", None],
    columns: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Write records to parquet file and return write summary."""

    rows = list(records)
    df = pd.DataFrame(rows)
    if columns:
        ordered = list(columns)
        for key in df.columns:
            if key not in ordered:
                ordered.append(key)
        for missing in ordered:
            if missing not in df.columns:
                df[missing] = None
        df = df[ordered]

    target = partition_dir / f"{file_stem}.parquet"
    df.to_parquet(target, index=False, compression=compression)

    return {
        "path": str(target),
        "rows": int(len(df.index)),
        "columns": list(df.columns),
    }


def write_json_sidecar(payload: Dict[str, Any], partition_dir: Path, file_name: str) -> str:
    """Write json sidecar payload for diagnostics and lineage metadata."""

    target = partition_dir / file_name
    with target.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
    return str(target)


def materialize_loader_payload(batch_like: Any) -> Dict[str, Any]:
    """Normalize dataclass or dictionary payloads to plain dictionaries."""

    return _to_dict(batch_like)


def materialize_records(records_like: Any) -> List[Dict[str, Any]]:
    """Normalize list payload of dict/dataclass records."""

    return _to_record_list(records_like)
