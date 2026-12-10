"""Ask the DSH agent to write the analysis section of a run report.

Reads one analysis directory (single-method or comparison layout), hands the
*facts only* to the agent, and stores the prose as ``agent-notes.md`` next to
the tool outputs.

Usage:
    python scripts/agent_report.py --run-dir runs/<session>/analysis-1
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "agent", ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from runtime import open_harness  # noqa: E402
from summary import collect_methods, load_json  # noqa: E402

INSTRUCTION = """你是病理图像分析助手，正在为一次真实运行撰写报告的**分析段落**。

下面 JSON 是本次分析的全部可用事实（样本、各方法的参数与指标、质控）：

<<<FACTS>>>

请写一段 150–220 字的中文正文，要求：

1. 开门见山：第一句说清**这张图是什么、跑了哪些方法、结果如何**；
2. 若有多个方法，必须做对比：谁的 Dice/IoU 更高、谁的召回更高，并给出
   一句可能的原因（例如更激进的提示点会导致召回高、精度低）；
3. 必须点出具体数字（Dice、IoU、细胞核数），只能使用 JSON 里出现过的数字；
4. 必须提醒：GT 是逐实例标注取并集后的二值掩膜，因此只是前景级指标，
   不能据此评价实例级 AJI/PQ；
5. 不要写“随着医学发展”这类空话，不要标题、不要表格。

输出格式：只输出正文 Markdown 段落本身（可含一到两个加粗词）。"""


def collect(run_dir: Path) -> dict:
    analysis = load_json(run_dir / "analysis.json")
    manifest = load_json(ROOT / "data" / "manifest.json")

    methods = collect_methods(run_dir)
    first = next(iter(methods.values()), {})
    first_segment = first.get("segment") or {}
    sample_id = analysis.get("sampleId") or (first_segment.get("input") or {}).get("image")
    sample = next((item for item in manifest.get("samples", []) if item["id"] == sample_id), {})

    facts_methods = {}
    for name, payload in methods.items():
        segment = payload.get("segment") or {}
        facts_methods[name] = {
            "params": (segment.get("params") or {}).get("resolvedMethod") or segment.get("params") or {},
            "segment": segment.get("metrics") or {},
            "evaluate": (payload.get("evaluate") or {}).get("metrics") or {},
            "measure": (payload.get("measure") or {}).get("metrics") or {},
        }

    return {
        "sample": {
            "id": sample_id,
            "width": sample.get("width"),
            "height": sample.get("height"),
            "dataset": manifest.get("dataset"),
        },
        "methods": facts_methods,
        "qc": (load_json(run_dir / "qc" / "result.json").get("metrics") or {}),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--session-id", default="")
    parser.add_argument("--model", default=os.environ.get("DSH_MODEL", "deepseek-flash"))
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    if not run_dir.is_dir():
        print(f"no such run dir: {run_dir}", file=sys.stderr)
        return 2
    if not os.environ.get("DEEPSEEK_API_KEY"):
        print("DEEPSEEK_API_KEY is not set", file=sys.stderr)
        return 2

    facts = collect(run_dir)
    if not facts["methods"]:
        print("no tool results found in run dir", file=sys.stderr)
        return 3

    prompt = INSTRUCTION.replace("<<<FACTS>>>", json.dumps(facts, ensure_ascii=False, indent=2))
    session_id = args.session_id or f"report-{run_dir.parent.name}"

    with open_harness(args.model) as harness:
        result = harness.run(prompt, session_id=session_id)

    text = (result.final_response or "").strip()
    if not text:
        print("agent returned an empty response", file=sys.stderr)
        return 3

    (run_dir / "agent-notes.md").write_text(text + "\n", encoding="utf-8")
    meta = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "model": args.model,
        "sessionId": session_id,
        "finishReason": result.finish_reason,
        "source": "agent/run via DSH SDK",
        "methods": sorted(facts["methods"]),
    }
    (run_dir / "agent-notes.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
