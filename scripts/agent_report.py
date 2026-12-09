"""Ask the DSH agent to write the opening section of an analysis report.

Reads the metrics of one analysis run, hands the *facts only* to the agent, and
stores the prose it returns as ``agent-notes.md`` next to the tool outputs.

Usage:
    python scripts/agent_report.py --run-dir runs/<session>/analysis-1

Environment:
    DEEPSEEK_API_KEY   required
    DSH_MODEL          optional, default deepseek-flash
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

INSTRUCTION = """你是病理图像分析助手，正在为一次真实运行撰写报告的**开头段**。

下面 JSON 是本次分析的全部可用事实（样本、分割参数、指标、质控、测量）：

<<<FACTS>>>

请写一段 120–200 字的中文正文，要求：

1. 开门见山：第一句就说出**这张图是什么、做了什么、结果如何**，不要写“随着医学发展”这类空话；
2. 必须点出本例的特点：样本 id 与尺寸、分割方法与阈值、细胞核数量、Dice 与 IoU；
3. 至少给出一句基于数据的解读，例如精确率与召回率的高低关系说明了什么、
   面积分布是否合理、质控项是否有异常；
4. 必须提醒：GT 是逐实例标注取并集后的二值掩膜，因此以上只是前景级指标，
   不能据此评价实例级 AJI/PQ；
5. 只能使用 JSON 中出现过的数字，不得编造任何新数据。

输出格式：只输出正文 Markdown 段落本身（可含一到两个加粗词），
不要标题、不要表格、不要“以下是……”之类的前后缀。"""


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def collect(run_dir: Path) -> dict:
    segment = load(run_dir / "segment" / "result.json")
    evaluate = load(run_dir / "evaluate" / "result.json")
    qc = load(run_dir / "qc" / "result.json")
    measure = load(run_dir / "measure" / "result.json")
    analysis = load(run_dir / "analysis.json")

    sample_id = analysis.get("sampleId") or segment.get("input", {}).get("image")
    manifest = load(ROOT / "data" / "manifest.json")
    sample = next((s for s in manifest.get("samples", []) if s["id"] == sample_id), {})

    return {
        "sample": {
            "id": sample_id,
            "width": sample.get("width"),
            "height": sample.get("height"),
            "dataset": manifest.get("dataset"),
        },
        "segment": {
            "params": segment.get("params", {}),
            "metrics": segment.get("metrics", {}),
        },
        "evaluate": evaluate.get("metrics", {}),
        "qc": qc.get("metrics", {}),
        "measure": measure.get("metrics", {}),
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
    prompt = INSTRUCTION.replace("<<<FACTS>>>",
                                 json.dumps(facts, ensure_ascii=False, indent=2))

    from deepseek_harness import DeepSeekHarness

    session_id = args.session_id or f"report-{run_dir.parent.name}"
    with DeepSeekHarness(
        provider="deepseek-official",
        model=args.model,
        cwd=str(ROOT),
        dsh_home=str(ROOT / ".dsh-home"),
        profile="sdk-minimal",
    ) as harness:
        result = harness.run(prompt, session_id=session_id)

    text = (result.final_response or "").strip()
    if not text:
        print("agent returned an empty response", file=sys.stderr)
        return 3

    notes = run_dir / "agent-notes.md"
    notes.write_text(text + "\n", encoding="utf-8")
    meta = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "model": args.model,
        "sessionId": session_id,
        "finishReason": result.finish_reason,
        "source": "agent/run via DSH SDK",
    }
    (run_dir / "agent-notes.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
