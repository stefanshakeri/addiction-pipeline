#!/usr/bin/env python3
"""Bronze loader for extracted YouTube video payloads."""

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


def load_video_bronze_batch(extract_batch: Any, config: LoadConfig = LoadConfig()) -> Dict[str, Any]:
    """Persist one video extractor batch into bronze layer parquet datasets."""

    payload = materialize_loader_payload(extract_batch)
    metadata = extract_run_metadata(payload)

    records = materialize_records(payload.get("records", []))
    raw_payloads = materialize_records(payload.get("raw_payloads", []))
    metrics = payload.get("metrics", {}) if isinstance(payload.get("metrics"), dict) else {}

    records_dir = build_dataset_partition_path(
        config, "bronze", "youtube_videos_extract_records", metadata["run_date"], metadata["run_id"]
    )
    raw_dir = build_dataset_partition_path(
        config, "bronze", "youtube_videos_extract_raw_payloads", metadata["run_date"], metadata["run_id"]
    )

    if is_already_loaded(records_dir) and not config.overwrite:
        return {
            "status": "skipped",
            "reason": "video bronze records already loaded for run_id",
            **metadata,
        }

    prepare_partition_dir(records_dir, overwrite=config.overwrite)
    prepare_partition_dir(raw_dir, overwrite=config.overwrite)

    records_write = write_records_parquet(
        records=records,
        partition_dir=records_dir,
        file_stem="records",
        compression=config.compression,
    )
    raw_write = write_records_parquet(
        records=raw_payloads,
        partition_dir=raw_dir,
        file_stem="raw_payloads",
        compression=config.compression,
    )

    metrics_path = write_json_sidecar(
        payload={"metrics": metrics, **metadata},
        partition_dir=records_dir,
        file_name="metrics.json",
    )

    return {
        "status": "loaded",
        **metadata,
        "records": records_write,
        "raw_payloads": raw_write,
        "metrics_path": metrics_path,
    }
