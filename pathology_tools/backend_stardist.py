"""StarDist 后端：SOTA 基线（2D_versatile_he，H&E 预训练）。"""

from __future__ import annotations

import pathlib
from typing import Any

import numpy as np

from common import MODELS_DIR, ParamError, register_backend

_MODEL_CACHE: dict[str, Any] = {}


def _get_model(name: str) -> Any:
    if name in _MODEL_CACHE:
        return _MODEL_CACHE[name]
    try:
        from stardist.models import StarDist2D
    except ImportError as exc:
        raise RuntimeError(
            "未安装 stardist；请在 Python 3.11 环境执行 pip install stardist tensorflow-cpu"
        ) from exc

    local = MODELS_DIR / name
    if (local / "config.json").exists():
        model = StarDist2D(None, name=name, basedir=str(MODELS_DIR))
    else:
        # 允许 from_pretrained 使用已缓存的权重；工具运行时不应联网。
        model = StarDist2D.from_pretrained(name)
    _MODEL_CACHE[name] = model
    return model


@register_backend("stardist")
def segment_stardist(image: np.ndarray, params: dict[str, Any]) -> dict[str, Any]:
    """返回 16 位实例标签、每个实例的置信度与方法元信息。"""
    model_name = str(params.get("model", "2D_versatile_he"))
    prob_thresh = float(params.get("probThreshold", 0.4))
    nms_thresh = float(params.get("nmsThreshold", 0.5))
    if not 0.0 < prob_thresh < 1.0 or not 0.0 < nms_thresh < 1.0:
        raise ParamError("probThreshold / nmsThreshold 必须在 (0, 1) 之间")

    model = _get_model(model_name)
    # StarDist 网络在 [0,1] float32 上训练；uint8 直接输入会退化为全前景。
    image_float = np.asarray(image, dtype=np.float32) / 255.0
    labels, details = model.predict_instances(
        image_float,
        prob_thresh=prob_thresh,
        nms_thresh=nms_thresh,
        show_tile_progress=False,
        verbose=False,
    )
    labels = np.asarray(labels, dtype=np.uint16)
    scores = np.asarray(details.get("prob", []), dtype=np.float32)
    return {
        "labels": labels,
        "scores": scores,
        "meta": {
            "method": "StarDist",
            "model": model_name,
            "probThreshold": prob_thresh,
            "nmsThreshold": nms_thresh,
            "prompted": False,
        },
    }
