# 算法层接口（pathology_tools/）

所有工具遵守 `docs/tool-contract.md`：`--input`、`--out-dir`、`--mask`（evaluate 必填）、
`--params key=value`；只写 `--out-dir`，失败也写 `result.json`，退出码 0/2/3。

## 工具与产物

| 工具 | 输入 | 关键 metrics | 必填 artifacts |
|---|---|---|---|
| `segment.py` | 原图路径或 manifest 样本 id | `nucleiCount`, `foregroundRatio` | `instanceMask`(uint16 PNG), `binaryMask` |
| `measure.py` | `instanceMask` 路径 | `objectCount`, `areaMean`, `areaP50` | `objectsCsv` |
| `qc.py` | `instanceMask` 路径 | `passed`, `checks` | `qcJson` |
| `evaluate.py` | 预测二值掩膜 + `--mask` 参考掩膜 | `dice`, `iou`, `precision`, `recall` | `evalJson` |
| `report.py` | 各工具 `result.json` 路径 | `sections` | `report`(Markdown) |

## 分割方法

```bash
# SOTA 基线：StarDist
python pathology_tools/segment.py --input TCGA-2Z-A9J9-01A-01-TS1 \
  --out-dir runs/demo/analysis-1/stardist \
  --params method=stardist --params probThreshold=0.69 --params nmsThreshold=0.3

# Our：苏木精点提示 + SAM 精修
python pathology_tools/segment.py --input TCGA-2Z-A9J9-01A-01-TS1 \
  --out-dir runs/demo/analysis-1/sam \
  --params method=sam --params peakThreshold=0.3 --params minDistance=7 --params maxArea=1000

# 第三方法：Cellpose CPSAM（纯自动，无需提示）
python pathology_tools/segment.py --input TCGA-2Z-A9J9-01A-01-TS1 \
  --out-dir runs/demo/analysis-1/cellpose \
  --params method=cellpose --params diameter=30 --params cellProbThreshold=0
```

权重均预置：`models/sam_vit_b_01ec64.pth`（SAM）、`models/2D_versatile_he/`（StarDist）、
`models/cellpose/cpsam`（Cellpose CPSAM，约 1.1 GB）；**工具运行时不联网**。
如需换权重，用 `--params checkpoint=...` 或 `--params model=...` 指定本地路径/名称。

注意解释器：Cellpose 4 要求 numpy≥2，StarDist 依赖 TensorFlow 2.15 要求 numpy<2。
因此 **StarDist 用项目 `.venv/Scripts/python.exe`**（numpy 1.26.4 已 pin），
SAM 与 Cellpose 用主环境 `D:\anaconda\envs\monuseg\python.exe`（numpy 2.2.6）。
三者的 `result.json` 结构完全相同，交互层无需区分。

## 扩展新方法

在 `backend_<name>.py` 中实现 `segment_<name>(image_rgb, params)` 并用
`@register_backend("<name>")` 注册，返回 `{"labels": uint16[H,W], "scores": ndarray, "meta": dict}`。
工具 CLI 与 `result.json` 结构不用改，agent 侧只需传 `--params method=<name>`。

## 语义提醒

- Our 方法是「提示式 SAM + 苏木精先验」，不是纯自动分割；`result.json` 的 `warnings` 会记录这一点。
- Cellpose 是纯自动分割（无需点提示），可作为与提示式 SAM 对照的自动基线。
- `evaluate.py` 只做二值前景指标；把 SOTA 掩膜当 `--mask` 并传 `referenceName=sota` 时，
  指标表示两方法前景一致性，不是对 GT 的精度。
- **GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ**；这条已逐字写入报告正文。

## 报告如何被前端消费

`report.py` 只写文件：`<out-dir>/artifacts/report.md`，并在自己的 `result.json` 登记
`{"kind":"report","path":"artifacts/report.md"}`。前端从 `tool/result` 的 `artifacts` 里取
`kind == "report"` 的项，拼 `/api/artifacts/{sessionId}/{analysisId}/report/{path}` 拉 Markdown
渲染。不要加 `reportMarkdown` 字段（schema 禁止额外字段），也不要把 `assistant/text` 当报告正文。

本地可视化（不依赖后端）：`python scripts/make_visual_report.py --run-dir runs/verify/analysis-1`
生成自包含 HTML，内含取报告 URL 的契约流程、StarDist/SAM 指标对比与四联对比图。

## 与 DeepSeekHarness 对接

中间编排层使用 DeepSeekHarness（`backend/session.py` 封装）。Harness 只通过上面的 CLI
调用工具，只读 `result.json` 的 `ok / metrics / artifacts / error`，不 import 本目录。
工具顺序、参数与事件约定见 `agent/prompts/task.md`。
