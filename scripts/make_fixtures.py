"""从 data/ 与 runs/verify/analysis-1 生成前端联调静态 fixtures。

用法：python scripts/make_fixtures.py
产出：docs/fixtures/（samples.json / session.json / events.jsonl / events.sse /
      report.md / comparison.png / artifacts_index.json / README.md）
字段严格照 docs/api-contract.md，后端未就绪时前端可直接替换 fetch 地址。
"""

from __future__ import annotations

import json
import pathlib
import shutil

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUN = ROOT / "runs/verify/analysis-1"
OUT = ROOT / "docs/fixtures"
SESSION = "verify"
ANALYSIS = "analysis-1"


def _load(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(obj, name: str) -> None:
    (OUT / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = _load(ROOT / "data/manifest.json")
    golden = _load(ROOT / "data/samples.golden.json")

    # GET /api/samples：manifest.samples 的只读投影，字段不变
    _dump(manifest["samples"], "samples.json")

    # GET /api/sessions/{sessionId}
    _dump(
        {
            "sessionId": SESSION,
            "status": "completed",
            "prompt": "对 golden 样本做 StarDist/SAM/Cellpose 分割、测量、质控并出报告",
            "analyses": [
                {
                    "id": ANALYSIS,
                    "status": "completed",
                    "tools": ["segment", "measure", "qc", "evaluate", "report"],
                }
            ],
        },
        "session.json",
    )

    report_result = _load(RUN / "report/result.json")
    report_artifact = next(a for a in report_result["artifacts"] if a["kind"] == "report")
    comparison_artifact = next(
        (a for a in report_result["artifacts"] if a["kind"] == "comparison"), None
    )

    events = []

    def add(event: str, data: dict) -> None:
        events.append({"event": event, "data": data})

    def tool_pair(tool_dir: str, tool_name: str, args: dict) -> None:
        r = _load(RUN / tool_dir / "result.json")
        add(
            "tool/call",
            {
                "sessionId": SESSION,
                "analysisId": ANALYSIS,
                "tool": tool_name,
                "args": args,
            },
        )
        add(
            "tool/result",
            {
                "sessionId": SESSION,
                "analysisId": ANALYSIS,
                "tool": tool_name,
                "ok": r["ok"],
                "metrics": r["metrics"],
                "durationMs": r.get("durationMs", 0),
                "artifacts": r["artifacts"],
            },
        )

    sample = golden["ids"][0]
    add("analysis/start", {"sessionId": SESSION, "analysisId": ANALYSIS})
    tool_pair(
        "stardist",
        "segment",
        {"input": sample, "method": "stardist", "probThreshold": 0.69, "nmsThreshold": 0.3},
    )
    tool_pair(
        "sam",
        "segment",
        {"input": sample, "method": "sam", "peakThreshold": 0.3, "minDistance": 7},
    )
    has_third = (RUN / "cellpose/result.json").is_file()
    if has_third:
        tool_pair(
            "cellpose",
            "segment",
            {"input": sample, "method": "cellpose", "diameter": 30, "cellProbThreshold": 0},
        )
    tool_pair("stardist/evaluate_gt", "evaluate", {"referenceName": "gt"})
    tool_pair("sam/evaluate_gt", "evaluate", {"referenceName": "gt"})
    tool_pair("compare", "evaluate", {"referenceName": "sota"})
    tool_pair("stardist/measure", "measure", {})
    tool_pair("sam/measure", "measure", {})
    tool_pair("stardist/qc", "qc", {})
    tool_pair("sam/qc", "qc", {})
    if has_third:
        tool_pair("cellpose/evaluate_gt", "evaluate", {"referenceName": "gt"})
        tool_pair("cellpose/measure", "measure", {})
        tool_pair("cellpose/qc", "qc", {})
        if (RUN / "compare_cellpose_sota/result.json").is_file():
            tool_pair("compare_cellpose_sota", "evaluate", {"referenceName": "sota"})
        if (RUN / "compare_cellpose_our/result.json").is_file():
            tool_pair("compare_cellpose_our", "evaluate", {"referenceName": "sota"})
    tool_pair("report", "report", {"sampleId": sample})
    add(
        "assistant/text",
        {
            "sessionId": SESSION,
            "text": "已完成分割、测量、质控与报告；详情见报告 artifact。",
        },
    )
    add("session/end", {"sessionId": SESSION, "status": "completed"})

    with (OUT / "events.jsonl").open("w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    with (OUT / "events.sse").open("w", encoding="utf-8") as f:
        for e in events:
            f.write(f"event: {e['event']}\n")
            f.write("data: " + json.dumps(e["data"], ensure_ascii=False) + "\n\n")

    shutil.copyfile(RUN / "report/artifacts/report.md", OUT / "report.md")
    if comparison_artifact:
        shutil.copyfile(RUN / "report/artifacts/comparison.png", OUT / "comparison.png")

    prefix = f"/api/artifacts/{SESSION}/{ANALYSIS}/report/"
    index = {prefix + report_artifact["path"]: "report.md"}
    if comparison_artifact:
        index[prefix + comparison_artifact["path"]] = "comparison.png"
    _dump(index, "artifacts_index.json")

    (OUT / "README.md").write_text(
        "\n".join(
            [
                "<!-- 由 scripts/make_fixtures.py 生成，请勿手工修改；修改请改脚本内 README 文本。 -->",
                "",
                "# 前端联调 fixtures",
                "",
                "后端未就绪时用本目录的静态数据先跑通渲染，字段与 `docs/api-contract.md` 一致；",
                "后端就绪后把 fetch 地址换成 `/api/…` 即可，无需改字段。",
                "",
                "| 文件 | 对应接口 / 用途 |",
                "|---|---|",
                "| `samples.json` | `GET /api/samples` 的响应体 |",
                "| `session.json` | `GET /api/sessions/{sessionId}` 的响应体 |",
                "| `events.jsonl` | SSE 事件序列，每行 `{event, data}` |",
                "| `events.sse` | 同序列的 SSE 原文，可直接喂给 EventSource mock |",
                "| `report.md` | `tool/result` 中 `kind=report` 的 artifact 文件 |",
                "| `comparison.png` | `kind=comparison` 的 artifact 文件 |",
                "| `artifacts_index.json` | artifact URL → 本地 fixture 文件映射 |",
                "",
                "报告取法（不要改成 reportMarkdown 或 assistant/text）：",
                "",
                "```js",
                "const a = evt.artifacts.find(x => x.kind === 'report');",
                "const url = `/api/artifacts/${sessionId}/${analysisId}/report/${a.path}`;",
                "const markdown = await (await fetch(url)).text();",
                "```",
                "",
                "重新生成：`python scripts/make_fixtures.py`。",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"[fixtures] {len(events)} 个事件写入 {OUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
