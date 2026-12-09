"""三层握手自检：数据层 / 算法层 / 交互层。

用法：python tests/check_integration.py
干净克隆（没有 runs/）也能运行：runs/ 存在则校验，不存在则跳过；
报告硬性声明以已提交的 docs/fixtures/report.md 为基线。
"""

from __future__ import annotations

import csv
import hashlib
import json
import pathlib
import sys

import jsonschema
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
FAILURES: list[str] = []
PHRASE = "GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ"


def check(condition: bool, message: str) -> None:
    if not condition:
        FAILURES.append(message)


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: pathlib.Path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_data_layer() -> None:
    manifest = load(ROOT / "data/manifest.json")
    schema = load(ROOT / "docs/schemas/manifest.schema.json")
    try:
        jsonschema.validate(manifest, schema)
    except jsonschema.ValidationError as exc:
        FAILURES.append(f"数据层: manifest 不合 schema: {exc.message}")

    samples = manifest.get("samples", [])
    check(len(samples) == 14, "数据层: manifest.samples 应为 14 条")
    missing_files = 0
    for s in samples:
        sid = s.get("id", "<无 id>")
        for key in ("id", "image", "mask", "width", "height", "split", "sha256"):
            check(key in s, f"数据层: 样本 {sid} 缺字段 {key}")
        for key in ("image", "mask"):
            rel = s.get(key)
            if not rel:
                continue
            path = ROOT / "data" / rel
            if not path.is_file():
                missing_files += 1
                continue  # 干净克隆未导入数据包；运行 scripts/import_official_package.py 补齐
            expected = (s.get("sha256") or {}).get(key)
            if expected:
                check(
                    sha256(path) == expected,
                    f"数据层: {sid} 的 {key} sha256 与 manifest 不一致",
                )
            with Image.open(path) as im:
                check(
                    im.size == (s.get("width"), s.get("height")),
                    f"数据层: {sid} 的 {key} 尺寸与 manifest 不一致",
                )

    golden = load(ROOT / "data/samples.golden.json")
    ids = {s.get("id") for s in samples}
    check(bool(golden.get("ids")), "数据层: samples.golden.json.ids 为空")
    for sid in golden.get("ids", []):
        check(sid in ids, f"数据层: golden 样本 {sid} 不在 manifest 中")
    if missing_files:
        print(f"SKIP 数据层: {missing_files} 个图像/掩膜未导入（运行 scripts/import_official_package.py）")

    csv_path = ROOT / "data/XY配对清单.csv"
    check(csv_path.is_file(), "数据层: 缺 data/XY配对清单.csv")
    if csv_path.is_file():
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        check(len(rows) == len(samples), "数据层: CSV 记录数与 manifest 不一致")
        csv_pairs = {(r.get("X"), r.get("Y")) for r in rows}
        manifest_pairs = {(s.get("image"), s.get("mask")) for s in samples}
        check(csv_pairs == manifest_pairs, "数据层: CSV 与 manifest 的 X/Y 配对不一致")
        by_pair = {(s.get("image"), s.get("mask")): s for s in samples}
        for row in rows:
            pair = (row.get("X"), row.get("Y"))
            sample = by_pair.get(pair)
            if not sample:
                continue
            sha = sample.get("sha256") or {}
            check(sha.get("image") == row.get("X_sha256"), f"数据层: CSV X_sha256 不符 {pair}")
            check(sha.get("mask") == row.get("Y_sha256"), f"数据层: CSV Y_sha256 不符 {pair}")


def check_algorithm_layer() -> None:
    schema = load(ROOT / "docs/schemas/result.schema.json")
    results = sorted((ROOT / "runs").rglob("result.json"))
    if results:
        for path in results:
            result = load(path)
            try:
                jsonschema.validate(result, schema)
            except jsonschema.ValidationError as exc:
                FAILURES.append(f"算法层: {path.relative_to(ROOT)} 不合 schema: {exc.message}")
                continue
            for artifact in result["artifacts"]:
                target = path.parent / artifact["path"]
                check(target.is_file(), f"算法层: artifact 未落盘 {path.parent.name}/{artifact['path']}")
    else:
        print("SKIP 算法层: runs/ 不存在，跳过 result.json 校验")

    for path in (ROOT / "runs").rglob("report/artifacts/report.md"):
        check(PHRASE in path.read_text(encoding="utf-8"), f"算法层: 报告缺硬性声明 {path}")

    report_result = ROOT / "runs/verify/analysis-1/report/result.json"
    if report_result.is_file():
        kinds = {a["kind"] for a in load(report_result)["artifacts"]}
        check("report" in kinds and "comparison" in kinds, "算法层: verify 报告缺 report/comparison artifact")
        rr = load(report_result)
        if rr.get("metrics", {}).get("methods") == 3:
            third_path = rr.get("params", {}).get("thirdResult")
            check(bool(third_path) and pathlib.Path(third_path).is_file(),
                  "算法层: 三方法报告缺 thirdResult 产物")


def check_interaction_layer() -> None:
    fx = ROOT / "docs/fixtures"
    required = [
        "samples.json", "session.json", "events.jsonl", "events.sse",
        "report.md", "artifacts_index.json",
    ]
    for name in required:
        check((fx / name).is_file(), f"交互层: fixtures 缺 {name}")

    fixture_report = fx / "report.md"
    if fixture_report.is_file():
        check(PHRASE in fixture_report.read_text(encoding="utf-8"),
              "交互层: fixtures/report.md 缺硬性声明")

    manifest_samples = load(ROOT / "data/manifest.json")["samples"]
    if (fx / "samples.json").is_file():
        check(
            load(fx / "samples.json") == manifest_samples,
            "交互层: fixtures/samples.json 与 manifest.samples 不一致",
        )

    session = load(fx / "session.json") if (fx / "session.json").is_file() else {}
    for key in ("sessionId", "status", "analyses"):
        check(key in session, f"交互层: session.json 缺 {key}")

    allowed = {
        "analysis/start", "tool/call", "tool/result", "assistant/text", "session/end"
    }
    report_event = None
    segment_methods: list[str] = []
    if (fx / "events.jsonl").is_file():
        for line in (fx / "events.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            check(e.get("event") in allowed, f"交互层: 未知事件 {e.get('event')}")
            data = e.get("data", {})
            if e.get("event") == "tool/result":
                for key in ("sessionId", "analysisId", "tool", "ok", "metrics", "durationMs", "artifacts"):
                    check(key in data, f"交互层: tool/result 缺 {key}")
                for a in data.get("artifacts", []):
                    check(
                        set(a.keys()) >= {"kind", "path"} and a["path"].startswith("artifacts/"),
                        f"交互层: tool/result artifact 不合规 {a}",
                    )
                if data.get("tool") == "segment":
                    segment_methods.append(data.get("metrics", {}).get("method", ""))
                if data.get("tool") == "report":
                    report_event = data

    if report_event is None:
        FAILURES.append("交互层: fixtures 缺 report 的 tool/result 事件")
    else:
        if report_event.get("metrics", {}).get("methods") == 3:
            check("cellpose" in segment_methods,
                  "交互层: 三方法 fixtures 缺 cellpose 的 segment 事件")
        if (fx / "artifacts_index.json").is_file():
            report_artifact = next(
                (a for a in report_event["artifacts"] if a["kind"] == "report"), None
            )
            if not report_artifact:
                FAILURES.append("交互层: report 事件缺 kind=report 的 artifact")
            else:
                sid, aid = report_event["sessionId"], report_event["analysisId"]
                url = f"/api/artifacts/{sid}/{aid}/report/{report_artifact['path']}"
                index = load(fx / "artifacts_index.json")
                check(url in index, f"交互层: artifacts_index 缺 {url}")
                target = fx / index.get(url, "")
                check(target.is_file(), f"交互层: 报告 fixture 不存在 {target}")
                if target.is_file() and report_artifact.get("sha256"):
                    check(
                        sha256(target) == report_artifact["sha256"],
                        "交互层: fixtures/report.md 与 report artifact sha256 不一致",
                    )


def main() -> int:
    check_data_layer()
    check_algorithm_layer()
    check_interaction_layer()
    if FAILURES:
        print(f"FAIL: {len(FAILURES)} 项对接检查未通过")
        for item in FAILURES:
            print(" -", item)
        return 1
    print("OK: 数据层 / 算法层 / 交互层握手检查全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
