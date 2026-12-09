# 病理细胞核分割对比报告 — TCGA-2Z-A9J9-01A-01-TS1

## 1. 任务与数据

样本：`TCGA-2Z-A9J9-01A-01-TS1`（MoNuSeg 测试集，1000×1000 H&E）。
所有产物由算法层工具生成，证据目录为 `runs/<session>/<analysis>/<tool>/`。

## 2. 方法

- **SOTA 基线**：StarDist `2D_versatile_he`，全卷积星形凸多边形预测 + NMS。
- **Our 方法**：苏木精通道检测核中心作为点提示，SAM（ViT-B）逐点精修边界，按置信度与面积阈值生成非重叠实例掩膜。
- **第三方法**：Cellpose（同一 CLI 后端注册机制接入，参数见下）。

实际参数（来自各工具 `result.json.params.resolvedMethod`）：

- SOTA: `{"method": "StarDist", "model": "2D_versatile_he", "probThreshold": 0.69, "nmsThreshold": 0.3, "prompted": false}`
- Our: `{"method": "SAM", "variant": "Hematoxylin-prompted SAM", "modelType": "vit_b", "checkpoint": "sam_vit_b_01ec64.pth", "minDistance": 7, "peakThreshold": 0.3, "minArea": 40, "maxArea": 1000, "promptCount": 1063, "candidateCount": 705, "prompted": true}`
- Cellpose: `{"method": "Cellpose", "variant": "CPSAM (automatic, prompt-free)", "checkpoint": "cpsam", "diameter": 30.0, "flowThreshold": 0.4, "cellProbThreshold": 0.0, "minSize": 15, "useBfloat16": false, "prompted": false}`

## 3. 定量结果

| 方法 | 核数 | 前景占比 | Dice(vs GT) | IoU(vs GT) | Precision(vs GT) | Recall(vs GT) | 面积均值(px) |
|---|---:|---:|---:|---:|---:|---:|---:|
| StarDist (SOTA) | nucleiCount=559 | foregroundRatio=0.231129 | dice=0.807829 | iou=0.677612 | precision=0.79935 | recall=0.81649 | areaMean=413.469 |
| SAM (Our) | nucleiCount=562 | foregroundRatio=0.261018 | dice=0.760426 | iou=0.613458 | precision=0.709821 | recall=0.818802 | areaMean=464.445 |
| Cellpose | nucleiCount=658 | foregroundRatio=0.232384 | dice=0.818278 | iou=0.692445 | precision=0.807525 | recall=0.82932 | areaMean=353.167 |

## 4. 方法间对比

- 前景一致性（Our vs SOTA，二值）：dice=0.802728 / iou=0.670464 / precision=0.756768 / recall=0.854631。
- 前景一致性（Cellpose vs SOTA）：dice=0.880342 / iou=0.78626 / precision=0.877965 / recall=0.882732。
- 前景一致性（Cellpose vs Our）：dice=0.811934 / iou=0.683409 / precision=0.861957 / recall=0.767399。
- Cellpose 作为自动分割基线，与提示式 SAM 的差异需结合五联图人工核查。
- 具体差异请结合五联对比图人工核查，避免只用单一数字下结论。

## 5. 指标边界与限制

> **硬性声明**：GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ。

- 该 GT 由 MoNuSeg 逐实例标注取并集得到，不保留实例 ID；
- 因此不计算 AJI / PQ，也不能据此断言“单个细胞核是否被拆对”。
- Our 方法依赖苏木精提示质量；参数 `peakThreshold` / `minDistance` 需随染色强度调整。
- 五联对比图见 artifact `kind=comparison`（`artifacts/comparison.png`）。
