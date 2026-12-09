"""Cellpose 后端：第三种自动分割算法（CPSAM 权重，纯自动、无需提示）。

与 StarDist / SAM 一样实现 segment_<name>(image_rgb, params) 并注册，
因此 segment.py 的 CLI、result.json 结构与 artifacts 完全不变。
权重必须预置在 models/cellpose/，工具运行时不联网。
"""

from __future__ import annotations

import os
import pathlib
from typing import Any

import numpy as np

from common import MODELS_DIR, ParamError, register_backend

_CELLPOSE_MODELS = MODELS_DIR / "cellpose"
# cellpose 在 import 时读取该环境变量决定模型缓存目录，必须在 import 前设置
os.environ.setdefault("CELLPOSE_LOCAL_MODELS_PATH", str(_CELLPOSE_MODELS))

_MODEL_CACHE: dict[tuple[str, bool], Any] = {}


def _get_model(checkpoint: pathlib.Path, use_bfloat16: bool) -> Any:
    key = (str(checkpoint), use_bfloat16)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    try:
        from cellpose import models as cp_models
    except ImportError as exc:
        raise RuntimeError("未安装 cellpose；请执行 pip install cellpose==4.2.1") from exc
    if not checkpoint.is_file():
        raise ParamError(
            f"Cellpose 权重不存在: {checkpoint}（请预下载到 models/cellpose/，工具不联网）"
        )
    model = cp_models.CellposeModel(
        gpu=False,
        pretrained_model=str(checkpoint),
        device=None,
        use_bfloat16=use_bfloat16,
    )
    _MODEL_CACHE[key] = model
    return model


@register_backend("cellpose")
def segment_cellpose(image: np.ndarray, params: dict[str, Any]) -> dict[str, Any]:
    checkpoint = pathlib.Path(
        str(params.get("checkpoint", _CELLPOSE_MODELS / "cpsam"))
    )
    diameter = float(params.get("diameter", 30.0))
    flow_threshold = float(params.get("flowThreshold", 0.4))
    cellprob_threshold = float(params.get("cellProbThreshold", 0.0))
    min_size = int(params.get("minSize", 15))
    # CPU 没有 bfloat16 硬件加速，float32 反而快数倍；默认关闭。
    use_bfloat16 = bool(params.get("useBfloat16", False))
    if diameter <= 0 or min_size < 0 or not 0.0 <= flow_threshold <= 1.0:
        raise ParamError("diameter/flowThreshold/minSize 参数不合法")

    model = _get_model(checkpoint, use_bfloat16)
    # H&E 三通道彩色图可直接送入 CPSAM；channels=[0,0] 表示灰度单通道。
    channels = [int(x) for x in params.get("channels", [0, 0])]
    masks, flows, styles = model.eval(
        image,
        channels=channels,
        diameter=diameter,
        flow_threshold=flow_threshold,
        cellprob_threshold=cellprob_threshold,
        min_size=min_size,
        normalize=True,
        progress=False,
    )
    labels = np.asarray(masks, dtype=np.uint16)
    if labels.max() == 0:
        raise RuntimeError("Cellpose 分割结果为空，请调整 diameter/cellProbThreshold")

    # Cellpose 的 cellprob 图可作为逐实例置信度代理（实例内均值）。
    cellprob = np.asarray(flows[2], dtype=np.float32)
    scores = []
    for label_id in range(1, int(labels.max()) + 1):
        scores.append(float(cellprob[labels == label_id].mean()))
    return {
        "labels": labels,
        "scores": np.asarray(scores, dtype=np.float32),
        "meta": {
            "method": "Cellpose",
            "variant": "CPSAM (automatic, prompt-free)",
            "checkpoint": checkpoint.name,
            "diameter": diameter,
            "flowThreshold": flow_threshold,
            "cellProbThreshold": cellprob_threshold,
            "minSize": min_size,
            "useBfloat16": use_bfloat16,
            "prompted": False,
        },
    }
