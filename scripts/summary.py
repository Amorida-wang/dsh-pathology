"""Single source of truth for reading tool results.

Both layouts are supported:

- single method:  ``<analysis>/segment/result.json``
- comparison:    ``<analysis>/segment-<method>/result.json``
"""

from __future__ import annotations

import json
from pathlib import Path


def load_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def collect_methods(analysis_dir: Path) -> dict:
    """Return ``{method: {segment, evaluate, measure}}`` result payloads."""
    methods: dict = {}
    for seg_path in sorted(analysis_dir.glob("segment-*/result.json")):
        name = seg_path.parent.name[len("segment-"):]
        methods[name] = {
            "segment": load_json(seg_path),
            "evaluate": load_json(analysis_dir / f"evaluate-{name}" / "result.json"),
            "measure": load_json(analysis_dir / f"measure-{name}" / "result.json"),
        }
    if not methods and (analysis_dir / "segment" / "result.json").is_file():
        methods["default"] = {
            "segment": load_json(analysis_dir / "segment" / "result.json"),
            "evaluate": load_json(analysis_dir / "evaluate" / "result.json"),
            "measure": load_json(analysis_dir / "measure" / "result.json"),
        }
    return methods


def collect_summary(analysis_dir: Path) -> dict:
    """Flat metrics for the primary method plus a per-method breakdown."""
    compact = {}
    for name, payload in collect_methods(analysis_dir).items():
        segment = (payload.get("segment") or {}).get("metrics") or {}
        evaluate = (payload.get("evaluate") or {}).get("metrics") or {}
        compact[name] = {
            "nucleiCount": segment.get("nucleiCount"),
            "foregroundRatio": segment.get("foregroundRatio"),
            "dice": evaluate.get("dice"),
            "iou": evaluate.get("iou"),
            "precision": evaluate.get("precision"),
            "recall": evaluate.get("recall"),
        }

    result: dict = {}
    if compact:
        if len(compact) > 1:
            result["methods"] = compact
        primary = compact.get("stardist") or compact.get("default") or next(iter(compact.values()))
        result.update({key: value for key, value in primary.items() if value is not None})
    else:
        segment = (load_json(analysis_dir / "segment" / "result.json") or {}).get("metrics") or {}
        evaluate = (load_json(analysis_dir / "evaluate" / "result.json") or {}).get("metrics") or {}
        for key, value in {**segment, **evaluate}.items():
            if key in ("dice", "iou", "precision", "recall", "nucleiCount",
                       "foregroundRatio", "objectCount", "method"):
                result[key] = value

    qc = (load_json(analysis_dir / "qc" / "result.json") or {}).get("metrics") or {}
    result["qcPassed"] = bool(qc.get("passed"))
    return result