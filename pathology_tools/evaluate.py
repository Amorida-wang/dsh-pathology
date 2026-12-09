"""二值前景评价：Dice / IoU / Precision / Recall。

注意：GT 是实例并集后的二值掩膜，只能算二值指标，不能算 AJI / PQ。
把 SOTA 掩膜作为 --mask 传入并设 params.referenceName=sota 时，本工具用于方法间对比。
"""

from __future__ import annotations

import json

try:
    from . import common
except ImportError:
    import common


def handler(run: common.ToolRun, args) -> None:
    pred = common.read_binary(common.resolve_input(args.input))
    ref = common.read_binary(common.resolve_input(args.mask))
    metrics = common.binary_metrics(pred, ref)
    reference = str(run.params.get("referenceName", "gt"))
    if reference != "gt":
        run.warn(f"参考掩膜标记为 {reference}，本次指标是方法间前景一致性，不是对 GT 的精度")
    payload = {
        "metrics": {k: v for k, v in metrics.items() if k in ("dice", "iou", "precision", "recall")},
        "confusion": {k: metrics[k] for k in ("tp", "fp", "fn")},
        "reference": reference,
        "limitation": "GT 为实例并集二值掩膜，不支持 AJI/PQ 等实例级指标",
    }
    run.add_artifact(
        "evalJson", "eval.json", content=json.dumps(payload, ensure_ascii=False, indent=2)
    )
    for key in ("dice", "iou", "precision", "recall"):
        run.metrics[key] = metrics[key]
    run.metrics["reference"] = reference


def main() -> None:
    try:
        from . import common as c
    except ImportError:
        import common as c
    c.execute("evaluate", handler)


if __name__ == "__main__":
    main()
