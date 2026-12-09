"""一键跑通 SOTA / Our / 第三方法的比较流程（golden 样本）。

按 docs/integration.md 的标准执行序列调用算法层 CLI：
  segment × 3 → evaluate(vs GT) × 3 → evaluate(vs SOTA) × 2 → measure/qc × 3
  → comparison figure → report（含 comparison artifact）

注意解释器分工（numpy 版本冲突）：
  StarDist → .venv/Scripts/python.exe（numpy<2 + TensorFlow）
  SAM / Cellpose → 主环境 python（numpy>=2）

用法（权重下载完成后）：
  python scripts/run_comparison.py --run-root runs/verify
  python scripts/run_comparison.py --run-root runs/verify --reuse-segment
    # 已有分割产物时跳过 segment ×3，只重跑评价/可视化/报告

产物目录：<run-root>/analysis-1/{stardist,sam,cellpose,...}
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAIN_PY = pathlib.Path(sys.executable).resolve()
VENV_PY = ROOT / ".venv/Scripts/python.exe"


def run(cmd: list[str], desc: str) -> None:
    print(f"\n>>> {desc}")
    print("    " + " ".join(str(c) for c in cmd))
    cp = subprocess.run([str(c) for c in cmd], cwd=ROOT, capture_output=True, text=True)
    if cp.returncode != 0:
        print(cp.stdout[-1500:])
        print(cp.stderr[-1500:], file=sys.stderr)
        raise SystemExit(f"失败: {desc}（退出码 {cp.returncode}）")
    if cp.stdout.strip():
        print("    " + cp.stdout.strip().splitlines()[-1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", default="runs/verify", help="例如 runs/verify")
    ap.add_argument("--no-third", action="store_true", help="跳过 Cellpose（仅两方法）")
    ap.add_argument("--reuse-segment", action="store_true",
                    help="复用已有 segmentation 产物，仅重跑评价/可视化/报告")
    args = ap.parse_args()

    base = pathlib.Path(args.run_root)
    if not base.is_absolute():
        base = ROOT / base
    a = base / "analysis-1"
    a.mkdir(parents=True, exist_ok=True)
    gt = ROOT / "data/masks/TCGA-2Z-A9J9-01A-01-TS1_mask.png"

    # 数据契约要求：runs/<session>/<analysis>/analysis.json 记录任务原文、样本、
    # 工具顺序与状态。可视化脚本也依赖 sampleId 字段，故两者都写。
    sample_id = "TCGA-2Z-A9J9-01A-01-TS1"
    tools = [
        "segment(stardist)", "segment(sam)",
        *([] if args.no_third else ["segment(cellpose)"]),
        "evaluate(vs gt) x3", "evaluate(sam vs stardist)",
        *([] if args.no_third else ["evaluate(cellpose vs sota/our)"]),
        "measure", "qc", "comparison figure", "report",
    ]
    analysis = {
        "sessionId": base.name,
        "analysisId": "analysis-1",
        "task": "用官方 MoNuSeg 学生数据包验证算法层：StarDist 产生 SOTA 结果，"
                "SAM 产生 Our 结果并对比，Cellpose 作为第三方法",
        "sampleId": sample_id,
        "sampleIds": [sample_id],
        "orchestrator": "DeepSeekHarness",
        "tools": tools,
        "status": "running",
    }
    (a / "analysis.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    def seg(method: str, out: pathlib.Path, py: pathlib.Path, *params: str) -> None:
        ready = (
            (out / "result.json").is_file()
            and (out / "artifacts/binary.png").is_file()
            and (out / "artifacts/instances.png").is_file()
        )
        if args.reuse_segment and ready:
            print(f"    reuse segment {method}: {out.relative_to(ROOT)}")
            return
        cmd = [py, ROOT / "pathology_tools/segment.py", "--input",
               "TCGA-2Z-A9J9-01A-01-TS1", "--out-dir", out, "--params", f"method={method}"]
        for p in params:
            cmd += ["--params", p]
        run(cmd, f"segment {method}")

    def ev(pred: pathlib.Path, out: pathlib.Path, ref: pathlib.Path, ref_name: str) -> None:
        run([MAIN_PY, ROOT / "pathology_tools/evaluate.py", "--input", str(pred),
             "--mask", str(ref), "--out-dir", out, "--params", f"referenceName={ref_name}"],
            f"evaluate {ref_name} → {out.relative_to(ROOT)}")

    def post(inst: pathlib.Path, out_dir: pathlib.Path) -> None:
        run([MAIN_PY, ROOT / "pathology_tools/measure.py", "--input", str(inst),
             "--out-dir", out_dir / "measure"], f"measure → {out_dir.name}")
        run([MAIN_PY, ROOT / "pathology_tools/qc.py", "--input", str(inst),
             "--out-dir", out_dir / "qc"], f"qc → {out_dir.name}")

    # 1) 三个方法分割
    seg("stardist", a / "stardist", VENV_PY, "probThreshold=0.69", "nmsThreshold=0.3")
    seg("sam", a / "sam", MAIN_PY, "peakThreshold=0.3", "minDistance=7", "maxArea=1000")
    if not args.no_third:
        seg("cellpose", a / "cellpose", MAIN_PY, "diameter=30", "cellProbThreshold=0")

    # 2) 对 GT 评价 + 3) 方法间一致性
    for name in (["stardist", "sam"] + ([] if args.no_third else ["cellpose"])):
        ev(a / name / "artifacts/binary.png", a / name / "evaluate_gt", gt, "gt")
    ev(a / "sam/artifacts/binary.png", a / "compare", a / "stardist/artifacts/binary.png", "sota")
    if not args.no_third:
        ev(a / "cellpose/artifacts/binary.png", a / "compare_cellpose_sota",
           a / "stardist/artifacts/binary.png", "sota")
        ev(a / "cellpose/artifacts/binary.png", a / "compare_cellpose_our",
           a / "sam/artifacts/binary.png", "sota")

    # 4) 测量 + 质控
    for name in (["stardist", "sam"] + ([] if args.no_third else ["cellpose"])):
        post(a / name / "artifacts/instances.png", a / name)

    # 5) 对比图
    fig = [MAIN_PY, ROOT / "scripts/make_comparison_figure.py",
           "--image", ROOT / "data/images/TCGA-2Z-A9J9-01A-01-TS1.png",
           "--gt", str(gt),
           "--sota", a / "stardist/artifacts/binary.png",
           "--our", a / "sam/artifacts/binary.png",
           "--out", a / "comparison.png"]
    if not args.no_third:
        fig += ["--third", a / "cellpose/artifacts/binary.png", "--third-name", "Cellpose"]
    run(fig, "生成对比图")

    # 6) 报告
    def load(path: pathlib.Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    params = [
        f"sotaResult={a/'stardist/result.json'}",
        f"ourResult={a/'sam/result.json'}",
        f"evalSota={a/'stardist/evaluate_gt/result.json'}",
        f"evalOur={a/'sam/evaluate_gt/result.json'}",
        f"compareResult={a/'compare/result.json'}",
        f"measureSota={a/'stardist/measure/result.json'}",
        f"measureOur={a/'sam/measure/result.json'}",
        "sampleId=TCGA-2Z-A9J9-01A-01-TS1",
        f"comparisonImage={a/'comparison.png'}",
    ]
    if not args.no_third:
        params += [
            "thirdName=Cellpose",
            f"thirdResult={a/'cellpose/result.json'}",
            f"evalThird={a/'cellpose/evaluate_gt/result.json'}",
            f"measureThird={a/'cellpose/measure/result.json'}",
            f"compareThirdResult={a/'compare_cellpose_sota/result.json'}",
            f"compareThirdOur={a/'compare_cellpose_our/result.json'}",
        ]
    run([MAIN_PY, ROOT / "pathology_tools/report.py", "--input", str(gt),
         "--out-dir", a / "report", *[x for p in params for x in ("--params", p)]],
        "生成报告")

    # 7) 可视化 + fixtures
    run([MAIN_PY, ROOT / "scripts/make_visual_report.py", "--run-dir", str(a)],
        "生成可视化 HTML")
    run([MAIN_PY, ROOT / "scripts/make_fixtures.py"], "刷新前端 fixtures")

    # 8) 校验
    for t in ("test_contracts.py", "check_integration.py"):
        run([MAIN_PY, ROOT / "tests" / t], f"校验 {t}")
    analysis["status"] = "completed"
    (a / "analysis.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n完成：{a}")


if __name__ == "__main__":
    main()
