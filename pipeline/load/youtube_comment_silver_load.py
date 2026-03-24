#!/usr/bin/env python3
"""Silver loader for transformed YouTube comment records."""

from __future__ import annotations

from typing import Any, Dict

from pipeline.load.common_load_utils import (
    LoadConfig,
    build_dataset_partition_path,
    extract_run_metadata,
    is_already_loaded,
    materialize_loader_payload,
    materialize_records,
    prepare_partition_dir,
    write_json_sidecar,
    write_records_parquet,
)
from pipeline.transform.youtube_comment_transform import CANONICAL_COMMENT_FIELDS


def load_comment_silver_result(transform_result: Any, config: LoadConfig = LoadConfig()) -> Dict[str, Any]:
    """Persist transformed canonical comment records and diagnostics in silver layer."""

    payload = materialize_loader_payload(transform_result)
    records = materialize_records(payload.get("records", []))
    rejected = materialize_records(payload.get("rejected_records", []))
    errors = payload.get("errors", []) if isinstance(payload.get("errors"), list) else []
    metrics = payload.get("metrics", {}) if isinstance(payload.get("metrics"), dict) else {}

    metadata = extract_run_metadata(
        {
            "run_id": (records[0].get("run_id") if records else None) or metrics.get("run_id"),
            "extracted_at": (records[0].get("extracted_at") if records else None) or metrics.get("extracted_at"),
            "metrics": metrics,
        }
    )

    records_dir = build_dataset_partition_path(
        config, "silver", "youtube_comments_canonical", metadata["run_date"], metadata["run_id"]
    )
    rejected_dir = build_dataset_partition_path(
        config, "silver", "youtube_comments_rejected", metadata["run_date"], metadata["run_id"]
    )

    if is_already_loaded(records_dir) and not config.overwrite:
        return {
            "status": "skipped",
            "reason": "comment silver canonical already loaded for run_id",
            **metadata,
        }

    prepare_partition_dir(records_dir, overwrite=config.overwrite)
    prepare_partition_dir(rejected_dir, overwrite=config.overwrite)

    records_write = write_records_parquet(
        records=records,
        partition_dir=records_dir,
        file_stem="canonical",
        compression=config.compression,
        columns=CANONICAL_COMMENT_FIELDS,
    )

    rejected_write = {"path": None, "rows": 0, "columns": []}
    if config.include_rejected:
        rejected_write = write_records_parquet(
            records=rejected,
            partition_dir=rejected_dir,
            file_stem="rejected",
            compression=config.compression,
        )

    diagnostics_path = write_json_sidecar(
        payload={"metrics": metrics, "errors": errors, **metadata},
        partition_dir=records_dir,
        file_name="diagnostics.json",
    )

    return {
        "status": "loaded",
        **metadata,
        "canonical": records_write,
        "rejected": rejected_write,
        "diagnostics_path": diagnostics_path,
    }
