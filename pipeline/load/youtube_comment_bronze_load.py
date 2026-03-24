#!/usr/bin/env python3
"""Bronze loader for extracted YouTube comment payloads."""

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


def load_comment_bronze_batch(extract_batch: Any, config: LoadConfig = LoadConfig()) -> Dict[str, Any]:
    """Persist one comment extractor batch into bronze layer parquet datasets."""

    payload = materialize_loader_payload(extract_batch)
    metrics = payload.get("metrics", {}) if isinstance(payload.get("metrics"), dict) else {}

    record = payload.get("record") if isinstance(payload.get("record"), dict) else {}
    raw_payload = payload.get("raw_payload") if isinstance(payload.get("raw_payload"), dict) else {}

    metadata = extract_run_metadata({
        "run_id": record.get("run_id") if record else raw_payload.get("run_id") if raw_payload else None,
        "extracted_at": record.get("extracted_at") if record else raw_payload.get("extracted_at") if raw_payload else None,
        "metrics": metrics,
    })

    record_rows = [record] if record else []
    raw_rows = [raw_payload] if raw_payload else []

    if record and isinstance(record.get("comments"), list):
        comment_rows = materialize_records(record.get("comments"))
        for row in comment_rows:
            row["video_id"] = record.get("video_id")
            row["run_id"] = record.get("run_id")
            row["extracted_at"] = record.get("extracted_at")
    else:
        comment_rows = []

    records_dir = build_dataset_partition_path(
        config, "bronze", "youtube_comments_extract_records", metadata["run_date"], metadata["run_id"]
    )
    raw_dir = build_dataset_partition_path(
        config, "bronze", "youtube_comments_extract_raw_payload", metadata["run_date"], metadata["run_id"]
    )
    comments_dir = build_dataset_partition_path(
        config, "bronze", "youtube_comments_extract_items", metadata["run_date"], metadata["run_id"]
    )

    if is_already_loaded(comments_dir) and not config.overwrite:
        return {
            "status": "skipped",
            "reason": "comment bronze items already loaded for run_id",
            **metadata,
        }

    prepare_partition_dir(records_dir, overwrite=config.overwrite)
    prepare_partition_dir(raw_dir, overwrite=config.overwrite)
    prepare_partition_dir(comments_dir, overwrite=config.overwrite)

    record_write = write_records_parquet(
        records=record_rows,
        partition_dir=records_dir,
        file_stem="record",
        compression=config.compression,
    )
    raw_write = write_records_parquet(
        records=raw_rows,
        partition_dir=raw_dir,
        file_stem="raw_payload",
        compression=config.compression,
    )
    comments_write = write_records_parquet(
        records=comment_rows,
        partition_dir=comments_dir,
        file_stem="comments",
        compression=config.compression,
    )

    metrics_path = write_json_sidecar(
        payload={"metrics": metrics, **metadata},
        partition_dir=comments_dir,
        file_name="metrics.json",
    )

    return {
        "status": "loaded",
        **metadata,
        "record": record_write,
        "raw_payload": raw_write,
        "comments": comments_write,
        "metrics_path": metrics_path,
    }
