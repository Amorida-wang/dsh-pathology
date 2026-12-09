"""SAM 后端：Our 方法 = 苏木精先验点提示 + SAM 边界精修 + 尺寸滤波。

SAM 本身是提示式分割模型，不能自动输出细胞核实例。这里用 H&E 图像的苏木精
通道做 nuclei 候选中心检测，把每个中心作为 point prompt 交给 SAM，得到单核
掩膜；再按置信度排序、尺寸过滤、非重叠赋值，得到 16 位实例标签。
"""

from __future__ import annotations

import pathlib
from typing import Any

import numpy as np
from scipy.ndimage import gaussian_filter
from skimage.feature import peak_local_max

from common import MODELS_DIR, ParamError, register_backend

_SAM_CACHE: dict[tuple[str, str], Any] = {}
# Macenko 风格 H&E 解混的苏木精方向（RGB 顺序）
_HEMATOXYLIN = np.array([0.644, 0.717, 0.267], dtype=np.float32)


def hematoxylin_channel(image: np.ndarray) -> np.ndarray:
    rgb = np.asarray(image, dtype=np.float32)
    od = -np.log((rgb + 1.0) / 256.0)
    h = od @ _HEMATOXYLIN
    lo, hi = np.percentile(h, (5.0, 99.5))
    if hi - lo < 1e-6:
        raise RuntimeError("苏木精通道退化，无法生成点提示")
    h = np.clip((h - lo) / (hi - lo), 0.0, 1.0)
    return gaussian_filter(h, sigma=2.0)


def _get_predictor(model_type: str, checkpoint: pathlib.Path) -> Any:
    key = (model_type, str(checkpoint))
    if key in _SAM_CACHE:
        return _SAM_CACHE[key]
    try:
        from segment_anything import SamPredictor, sam_model_registry
    except ImportError as exc:
        raise RuntimeError("未安装 segment-anything；请执行 pip install segment-anything") from exc
    if not checkpoint.exists():
        raise ParamError(f"SAM 权重不存在: {checkpoint}（请预下载到 models/，工具不联网）")
    if model_type not in sam_model_registry:
        raise ParamError(f"未知 SAM 模型类型: {model_type}")
    sam = sam_model_registry[model_type](checkpoint=str(checkpoint))
    sam.to(device="cpu")
    sam.eval()
    predictor = SamPredictor(sam)
    _SAM_CACHE[key] = predictor
    return predictor


@register_backend("sam")
def segment_sam(image: np.ndarray, params: dict[str, Any]) -> dict[str, Any]:
    model_type = str(params.get("modelType", "vit_b"))
    ckpt = pathlib.Path(
        str(params.get("checkpoint", MODELS_DIR / "sam_vit_b_01ec64.pth"))
    )
    min_distance = int(params.get("minDistance", 7))
    peak_threshold = float(params.get("peakThreshold", 0.22))
    min_area = int(params.get("minArea", 40))
    max_area = int(params.get("maxArea", 1400))
    max_points = int(params.get("maxPoints", 1200))

    if min_distance < 1 or max_points < 1 or min_area < 1 or max_area <= min_area:
        raise ParamError("minDistance/maxPoints/minArea/maxArea 参数不合法")

    h = hematoxylin_channel(image)
    peaks = peak_local_max(
        h,
        min_distance=min_distance,
        threshold_abs=peak_threshold,
        exclude_border=False,
    )
    if len(peaks) == 0:
        raise RuntimeError("没有检测到细胞核候选点，请降低 peakThreshold 或增大 maxPoints")
    # 候选点过多时保留苏木精响应最强的若干个
    if len(peaks) > max_points:
        order = np.argsort(h[peaks[:, 0], peaks[:, 1]])[::-1][:max_points]
        peaks = peaks[order]
    points = peaks[:, ::-1].astype(np.float32)  # (y, x) -> (x, y)

    predictor = _get_predictor(model_type, ckpt)
    predictor.set_image(image)

    candidates: list[tuple[float, np.ndarray]] = []
    for x, y in points:
        masks, scores, _ = predictor.predict(
            point_coords=np.array([[x, y]], dtype=np.float32),
            point_labels=np.array([1], dtype=np.int32),
            multimask_output=False,
        )
        mask = masks[0]
        area = int(mask.sum())
        if min_area <= area <= max_area:
            candidates.append((float(scores[0]), mask))

    # 高分优先、非重叠赋值：一个像素只归属一个细胞核实例
    labels = np.zeros(h.shape, dtype=np.uint16)
    instance_scores: list[float] = []
    label_id = 0
    for score, mask in sorted(candidates, key=lambda item: item[0], reverse=True):
        free = labels == 0
        region = mask & free
        if int(region.sum()) < min_area:
            continue
        label_id += 1
        labels[region] = label_id
        instance_scores.append(score)

    return {
        "labels": labels,
        "scores": np.asarray(instance_scores, dtype=np.float32),
        "meta": {
            "method": "SAM",
            "variant": "Hematoxylin-prompted SAM",
            "modelType": model_type,
            "checkpoint": ckpt.name,
            "minDistance": min_distance,
            "peakThreshold": peak_threshold,
            "minArea": min_area,
            "maxArea": max_area,
            "promptCount": int(len(points)),
            "candidateCount": int(len(candidates)),
            "prompted": True,
        },
    }
