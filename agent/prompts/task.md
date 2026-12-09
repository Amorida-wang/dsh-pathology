# DeepSeekHarness 编排提示词：病理图像分析

> 中间 Agent 编排层由 **DeepSeekHarness** 驱动（`backend/session.py` 负责封装）。
> 本文件是给 harness 的任务说明与工具用法；算法层只暴露 CLI，harness 不 import
> `pathology_tools`，也不读取算法源码。样本一律取自 `data/samples.golden.json`，
> 产物写入 `runs/<sessionId>/<analysisId>/<tool>/`。

## 角色与边界

- 你（DeepSeekHarness）负责任务理解、工具选择与顺序、状态管理与结果校验。
- 病理算法层提供 5 个命令行工具；每次调用只传 `--input / --out-dir / --mask / --params`。
- 工具成功时退出码 0 并写 `result.json`（`ok: true`）；失败时退出码 2/3 且仍写
  `result.json`（`ok: false` + `error.code/message`）。**不要猜测失败原因，读 error。**
- 禁止联网、禁止写 `data/`、禁止写其他工具目录。

## 工具清单（harness 可调用）

| 工具 | 命令 | 要点 |
|---|---|---|
| `segment` | `python pathology_tools/segment.py --input <样本id或图路径> --out-dir <dir> --params method=stardist\|sam\|cellpose ...` | 产出 `instanceMask`(uint16)、`binaryMask`；返回 `nucleiCount`、`foregroundRatio`。stardist=SOTA，sam=Our（提示式），cellpose=第三方法（CPSAM 自动分割） |
| `measure` | `python pathology_tools/measure.py --input <instances.png> --out-dir <dir>` | 产出 `objectsCsv`；返回 `objectCount`、`areaMean`、`areaP50` |
| `qc` | `python pathology_tools/qc.py --input <instances.png> --out-dir <dir>` | 产出 `qcJson`；返回 `passed`、`checks` |
| `evaluate` | `python pathology_tools/evaluate.py --input <pred_binary.png> --mask <ref_binary.png> --out-dir <dir> [--params referenceName=gt\|sota]` | 二值 Dice/IoU/Precision/Recall；`referenceName=sota` 表示方法间对比而非对 GT |
| `report` | `python pathology_tools/report.py --input <任意路径> --out-dir <dir> --params sotaResult=... --params ourResult=... ...` | 汇总 Markdown 报告；返回 `sections` |

## 标准执行序列（SOTA / Our / 第三方法对比）

1. `segment method=stardist`（SOTA 基线，默认 `probThreshold=0.69`、`nmsThreshold=0.3`）。
2. `segment method=sam`（Our：苏木精点提示 + SAM ViT-B；建议 `peakThreshold=0.3`、`minDistance=7`、`maxArea=1000`）。
3. `segment method=cellpose`（第三方法：CPSAM 纯自动分割，建议 `diameter=30`、`cellProbThreshold=0`）。
4. `evaluate` 三个方法的 `binary.png` 分别对 `data/masks/<id>_mask.png`，`referenceName=gt`。
5. `evaluate` Our 对 SOTA 的 `binary.png`，`referenceName=sota`；可选第三方法对 SOTA / Our 各做一次。
6. `measure` 与 `qc` 分别作用于三个方法的 `instances.png`。
7. `report` 汇总各 `result.json`（`sotaResult / ourResult / evalSota / evalOur / compareResult / measureSota / measureOur / sampleId`；
   第三方法追加 `thirdName=Cellpose / thirdResult / evalThird / measureThird / compareThirdResult / compareThirdOur`；
   可选 `comparisonImage` 把四/五联图登记为 artifact）。

## 状态与事件

- 每步调用前向后端发 `tool/call`（tool、args），完成后发 `tool/result`
  （ok、metrics、durationMs、artifacts）；阶段开始/结束发 `analysis/start`、`session/end`；
  需要说明时发 `assistant/text`。
- 判断成功的唯一依据：`result.json.ok === true` 且退出码 0；artifacts 的 `sha256` 用于落盘校验。
- 报告走**文件**，不走事件字段：`report.py` 写 `<out-dir>/artifacts/report.md`，并在自己的
  `result.json` 登记 `{"kind":"report","path":"artifacts/report.md"}`；前端从 `tool/result`
  的 `artifacts` 里取 `kind == "report"` 的项，拼
  `GET /api/artifacts/{sessionId}/{analysisId}/report/artifacts/report.md` 拉原文渲染。
- 不要使用 `reportMarkdown` 字段，也不要把 `assistant/text` 当报告正文——那是模型口头总结。
- 报告里必须逐字保留指标边界声明：GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ。

## 备注

`agent/profile/cordis.patch.yml` 用于第二阶段把上述工具注册成 harness 原生插件；
当前阶段先用 CLI 调用方式联调。

## 写报告时

1. 先读 `agent/skills/scientific-writing.md` 的规则：不编造证据、不隐藏不确定性、指标只能来自 `runs/` 里的 `result.json`；
2. 用 `report.py` 产出 Markdown 报告；
3. 需要网页版时运行 `python scripts/make_visual_report.py --run-dir runs/<sessionId>/<analysisId>`，
   生成自包含 HTML（规则见 `agent/skills/README.md`）。