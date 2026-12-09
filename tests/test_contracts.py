"""契约断言：result.schema.json 的 artifacts 约束 + 产物落盘校验。

可直接运行：python tests/test_contracts.py
也可用 pytest 运行：pytest tests/test_contracts.py

干净克隆（没有 runs/）也能运行：schema 与 fixtures 必查；runs/ 存在则追加校验。
"""

from __future__ import annotations

import json
import pathlib
import re

import jsonschema

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "docs/schemas/result.schema.json"
PHRASE = "GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ"


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _all_results() -> list[pathlib.Path]:
    return sorted((ROOT / "runs").rglob("result.json"))


def test_result_schema_artifacts() -> None:
    """artifacts 必填，元素 {kind, path}，path 限 artifacts/ 前缀，额外字段禁填。"""
    schema = _schema()
    assert schema["additionalProperties"] is False, "result 顶层必须禁止额外字段"
    assert "artifacts" in schema["required"], "artifacts 必须必填"

    assert "reportMarkdown" not in schema["properties"], "报告正文不走事件字段"
    artifacts = schema["properties"]["artifacts"]
    assert artifacts["type"] == "array"
    item = artifacts["items"]
    assert item["type"] == "object"
    assert item["additionalProperties"] is False, "artifact 元素必须禁止额外字段"
    assert set(item["required"]) == {"kind", "path"}, "artifact 元素必须且只需 kind/path"
    assert set(item["properties"]) == {"kind", "path", "sha256"}, "sha256 只能是可选扩展"
    assert item["properties"]["path"]["pattern"] == r"^artifacts/"
    assert re.match(item["properties"]["path"]["pattern"], "artifacts/report.md")
    assert not re.match(item["properties"]["path"]["pattern"], "../secret.txt")
    assert not re.match(item["properties"]["path"]["pattern"], "instances.png")


def test_all_result_artifacts_exist() -> None:
    """若 runs/ 存在：每份 result.json 通过 schema，且登记的 artifact 真实存在。"""
    schema = _schema()
    results = _all_results()
    if not results:
        print("SKIP test_all_result_artifacts_exist: runs/ 不存在")
        return
    for path in results:
        result = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.validate(result, schema)
        for artifact in result["artifacts"]:
            target = path.parent / artifact["path"]
            assert target.is_file(), f"artifact 未落盘: {path} -> {artifact['path']}"


def test_report_artifact() -> None:
    """报告走文件：fixtures/report.md 必须存在；runs 中的 report 必须登记 artifact。"""
    fixture = ROOT / "docs/fixtures/report.md"
    assert fixture.is_file(), "fixtures/report.md 不存在"
    assert fixture.read_text(encoding="utf-8").lstrip().startswith("#"), "报告应为 Markdown"

    reports = sorted((ROOT / "runs").rglob("report/result.json"))
    if not reports:
        print("SKIP test_report_artifact: runs/ 不存在")
        return
    found = False
    for path in reports:
        result = json.loads(path.read_text(encoding="utf-8"))
        matches = [a for a in result["artifacts"] if a["kind"] == "report"]
        if not matches:
            continue
        artifact = matches[0]
        assert artifact["path"] == "artifacts/report.md", artifact
        target = path.parent / artifact["path"]
        assert target.is_file(), f"report.md 未落盘: {target}"
        assert target.read_text(encoding="utf-8").lstrip().startswith("#"), "报告应为 Markdown"
        found = True
    assert found, "report 工具未登记 kind=report 的 artifact"


def test_report_metric_boundary() -> None:
    """报告正文必须逐字写明二值 GT 的指标边界（含 fixtures 与可选 runs）。"""
    fixture = ROOT / "docs/fixtures/report.md"
    assert PHRASE in fixture.read_text(encoding="utf-8"), "fixtures 报告缺少指标边界声明"
    for path in (ROOT / "runs").rglob("report/artifacts/report.md"):
        assert PHRASE in path.read_text(encoding="utf-8"), f"报告缺少指标边界声明: {path}"


def test_cellpose_backend_registered() -> None:
    """cellpose 必须是已注册后端；若已有产物则其 result  schema 合法。"""
    schema = _schema()
    import sys

    sys.path.insert(0, str(ROOT / "pathology_tools"))
    import common  # noqa: PLC0415

    common.get_backend("cellpose")
    for path in (ROOT / "runs").rglob("cellpose/result.json"):
        result = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.validate(result, schema)
        assert result["metrics"].get("method") == "cellpose", path
        meta = result.get("params", {}).get("resolvedMethod", {})
        assert meta.get("method") == "Cellpose" and meta.get("prompted") is False, path


def main() -> int:
    tests = [
        test_result_schema_artifacts,
        test_all_result_artifacts_exist,
        test_report_artifact,
        test_report_metric_boundary,
        test_cellpose_backend_registered,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"OK: {len(tests)} 项契约断言通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
