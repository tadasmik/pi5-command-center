"""Downsample telemetry so 7d/30d charts stay readable on the Pi."""

from __future__ import annotations

NUMERIC_KEYS = (
    "cpu_temp_c",
    "load_1m",
    "load_5m",
    "load_15m",
    "ram_used_mb",
    "ram_total_mb",
    "disk_used_pct",
    "disk_free_gb",
    "anomaly_score",
)


def downsample(points: list[dict], max_points: int = 480) -> tuple[list[dict], bool]:
    if len(points) <= max_points:
        return points, False
    size = len(points) / max_points
    output: list[dict] = []
    index = 0.0
    while int(index) < len(points):
        chunk = points[int(index) : int(index + size)]
        if not chunk:
            break
        merged: dict = {"ts_utc": chunk[0]["ts_utc"]}
        for key in NUMERIC_KEYS:
            values = [row[key] for row in chunk if row.get(key) is not None]
            merged[key] = (sum(values) / len(values)) if values else None
        output.append(merged)
        index += size
    return output, True
