"""汇总报告：把多个方法的 result.json 拼成可展示的 Markdown。

固定前两行为 SOTA(StarDist) 与 Our(SAM)；可选 thirdName/thirdResult/
evalThird/measureThird/compareThirdResult/compareThirdOur 加入第三种方法，
便于把 Cellpose 等新算法按同一流程并排比较。
"""

from __future__ import annotations

import json
import pathlib

try:
    from . import common
except ImportError:
    import common


def _load(path_value: str | None) -> dict | None:
    if not path_value:
        return None
    p = pathlib.Path(path_value)
    if not p.is_absolute():
        p = common.PROJECT_ROOT / p
    p = p.resolve()
    if not p.exists():
        raise common.ParamError(f"报告输入不存在: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _fmt(result: dict | None, keys: tuple[str, ...]) -> str:
    if result is None:
        return "—"
    m = result.get("metrics", {})
    return " / ".join(f"{k}={m.get(k, '—')}" for k in keys)


def _single_method(run: common.ToolRun, arguments, analysis_dir: pathlib.Path | None) -> bool:
    """Render a one-method report by scanning the analysis directory.

    Used when no ``sotaResult``/``ourResult`` params are supplied (the common
    case for the web pipeline, which runs StarDist only).
    """
    def load_tool(name: str) -> dict | None:
        if analysis_dir is None:
            return None
        path = analysis_dir / name / "result.json"
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    segment = load_tool("segment")
    if segment is None:
        return False
    evaluate = load_tool("evaluate")
    qc = load_tool("qc")
    measure = load_tool("measure")

    sample = (segment.get("input") or {}).get("image") or "unknown"
    resolved = (segment.get("params") or {}).get("resolvedMethod") or {}
    method = resolved.get("method") or (segment.get("metrics") or {}).get("method") or "StarDist"
    model = resolved.get("model") or ""

    def metric(source: dict | None, key: str):
        value = ((source or {}).get("metrics") or {}).get(key)
        return "—" if value is None else value

    lines = [
        f"# 分析报告 — {sample}",
        "",
        "## 1. 任务与样本",
        "",
        f"- 样本：`{sample}`（MoNuSeg 测试集，1000×1000 H&E）",
        f"- 方法：{method}" + (f"（{model}）" if model else ""),
        f"- 产物目录：`{analysis_dir}`" if analysis_dir else "- 产物目录：—",
        "",
        "## 2. 定量结果",
        "",
        "| 方法 | 核数 | 前景占比 | Dice(vs GT) | IoU(vs GT) | Precision(vs GT) | Recall(vs GT) | 面积均值(px) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| {method} | {metric(segment, 'nucleiCount')} | {metric(segment, 'foregroundRatio')} "
        f"| {metric(evaluate, 'dice')} | {metric(evaluate, 'iou')} "
        f"| {metric(evaluate, 'precision')} | {metric(evaluate, 'recall')} "
        f"| {metric(measure, 'areaMean')} |",
        "",
        "## 3. 质控",
        "",
    ]
    checks = ((qc or {}).get("metrics") or {}).get("checks") or []
    passed = bool(((qc or {}).get("metrics") or {}).get("passed"))
    lines.append(f"- 结论：**{'通过' if passed else '未通过'}**")
    for item in checks:
        lines.append(f"- {'✅' if item.get('passed') else '❌'} {item.get('name')}：{item.get('detail')}")
    lines += [
        "",
        "## 4. 口径与限制",
        "",
        "> **硬性声明**：GT 是逐实例标注取并集后的二值掩膜，只能算前景级 "
        "Dice/IoU/Precision/Recall，不能算 AJI/PQ。",
        "",
        "- 本轮只运行了单方法，未做 SAM/Cellpose 对比。",
        "",
    ]
    text = "\n".join(lines)
    run.add_artifact("report", "report.md", content=text)
    run.metrics["sections"] = sum(1 for line in lines if line.startswith("## "))
    run.metrics["methods"] = 1
    return True


def handler(run: common.ToolRun, args) -> None:
    p = run.params
    sota = _load(p.get("sotaResult"))
    our = _load(p.get("ourResult"))

    if sota is None and our is None:
        analysis_dir = None
        raw_input = getattr(args, "input", None)
        if raw_input:
            analysis_dir = pathlib.Path(raw_input)
            if not analysis_dir.is_absolute():
                analysis_dir = common.PROJECT_ROOT / analysis_dir
            analysis_dir = analysis_dir.resolve()
        if _single_method(run, args, analysis_dir):
            return
    eval_sota = _load(p.get("evalSota"))
    eval_our = _load(p.get("evalOur"))
    compare = _load(p.get("compareResult"))
    measure_sota = _load(p.get("measureSota"))
    measure_our = _load(p.get("measureOur"))

    # 可选第三方法（如 Cellpose）：不传则保持原有两方法报告。
    third_name = str(p.get("thirdName", "Third"))
    third = _load(p.get("thirdResult"))
    eval_third = _load(p.get("evalThird"))
    measure_third = _load(p.get("measureThird"))
    compare_third_sota = _load(p.get("compareThirdResult"))
    compare_third_our = _load(p.get("compareThirdOur"))

    sample = p.get("sampleId", "TCGA-2Z-A9J9-01A-01-TS1")
    lines = [
        f"# 病理细胞核分割对比报告 — {sample}",
        "",
        "## 1. 任务与数据",
        "",
        f"样本：`{sample}`（MoNuSeg 测试集，1000×1000 H&E）。",
        "所有产物由算法层工具生成，证据目录为 `runs/<session>/<analysis>/<tool>/`。",
        "",
        "## 2. 方法",
        "",
        "- **SOTA 基线**：StarDist `2D_versatile_he`，全卷积星形凸多边形预测 + NMS。",
        "- **Our 方法**：苏木精通道检测核中心作为点提示，SAM（ViT-B）逐点精修边界，"
        "按置信度与面积阈值生成非重叠实例掩膜。",
    ]
    if third:
        lines.append(f"- **第三方法**：{third_name}（同一 CLI 后端注册机制接入，参数见下）。")
    lines += [
        "",
        "实际参数（来自各工具 `result.json.params.resolvedMethod`）：",
        "",
        f"- SOTA: `{json.dumps((sota or {}).get('params', {}).get('resolvedMethod', {}), ensure_ascii=False)}`",
        f"- Our: `{json.dumps((our or {}).get('params', {}).get('resolvedMethod', {}), ensure_ascii=False)}`",
    ]
    if third:
        lines.append(
            f"- {third_name}: `{json.dumps((third or {}).get('params', {}).get('resolvedMethod', {}), ensure_ascii=False)}`"
        )
    lines += [
        "",
        "## 3. 定量结果",
        "",
        "| 方法 | 核数 | 前景占比 | Dice(vs GT) | IoU(vs GT) | Precision(vs GT) | Recall(vs GT) | 面积均值(px) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        f"| StarDist (SOTA) | {_fmt(sota, ('nucleiCount',))} | {_fmt(sota, ('foregroundRatio',))} "
        f"| {_fmt(eval_sota, ('dice',))} | {_fmt(eval_sota, ('iou',))} "
        f"| {_fmt(eval_sota, ('precision',))} | {_fmt(eval_sota, ('recall',))} "
        f"| {_fmt(measure_sota, ('areaMean',))} |",
        f"| SAM (Our) | {_fmt(our, ('nucleiCount',))} | {_fmt(our, ('foregroundRatio',))} "
        f"| {_fmt(eval_our, ('dice',))} | {_fmt(eval_our, ('iou',))} "
        f"| {_fmt(eval_our, ('precision',))} | {_fmt(eval_our, ('recall',))} "
        f"| {_fmt(measure_our, ('areaMean',))} |",
    ]
    if third:
        lines.append(
            f"| {third_name} | {_fmt(third, ('nucleiCount',))} | {_fmt(third, ('foregroundRatio',))} "
            f"| {_fmt(eval_third, ('dice',))} | {_fmt(eval_third, ('iou',))} "
            f"| {_fmt(eval_third, ('precision',))} | {_fmt(eval_third, ('recall',))} "
            f"| {_fmt(measure_third, ('areaMean',))} |"
        )
    lines += [
        "",
        "## 4. 方法间对比",
        "",
        f"- 前景一致性（Our vs SOTA，二值）：{_fmt(compare, ('dice', 'iou', 'precision', 'recall'))}。",
    ]
    if third:
        if compare_third_sota:
            lines.append(
                f"- 前景一致性（{third_name} vs SOTA）：{_fmt(compare_third_sota, ('dice', 'iou', 'precision', 'recall'))}。"
            )
        if compare_third_our:
            lines.append(
                f"- 前景一致性（{third_name} vs Our）：{_fmt(compare_third_our, ('dice', 'iou', 'precision', 'recall'))}。"
            )
        lines.append(
            f"- {third_name} 作为自动分割基线，与提示式 SAM 的差异需结合五联图人工核查。"
        )
    lines += [
        f"- 具体差异请结合{'五联' if third else '四联'}对比图人工核查，避免只用单一数字下结论。",
        "",
        "## 5. 指标边界与限制",
        "",
        "> **硬性声明**：GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ。",
        "",
        "- 该 GT 由 MoNuSeg 逐实例标注取并集得到，不保留实例 ID；",
        "- 因此不计算 AJI / PQ，也不能据此断言“单个细胞核是否被拆对”。",
        "- Our 方法依赖苏木精提示质量；参数 `peakThreshold` / `minDistance` 需随染色强度调整。",
        "",
    ]
    comparison = p.get("comparisonImage")
    if comparison:
        cp = pathlib.Path(comparison)
        if not cp.is_absolute():
            cp = common.PROJECT_ROOT / cp
        cp = cp.resolve()
        if not cp.is_file():
            raise common.ParamError(f"对比图不存在: {cp}")
        lines.insert(
            -1,
            f"- {'五联' if third else '四联'}对比图见 artifact `kind=comparison`（`artifacts/comparison.png`）。",
        )
        run.add_artifact("comparison", "comparison.png", source=cp)
    text = "\n".join(lines)
    run.add_artifact("report", "report.md", content=text)
    run.metrics["sections"] = sum(1 for line in lines if line.startswith("## "))
    run.metrics["methods"] = 3 if third else 2


def main() -> None:
    try:
        from . import common as c
    except ImportError:
        import common as c
    c.execute("report", handler)


if __name__ == "__main__":
    main()
