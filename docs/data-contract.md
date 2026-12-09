# 数据契约 v1.0

## 目录

```
data/
├─ images/                  # 14 张 1000×1000 RGB PNG，只读
├─ masks/                   # 14 张二值 GT，0/255，只读
├─ manifest.json            # 样本索引，唯一入口
├─ samples.golden.json      # 联调固定样本（1–2 张）
└─ README.md                # 来源、许可、指标边界
```

硬规则：`images/` 与 `masks/` **只读**。任何预处理结果写入 `runs/`，不得回写数据目录。

## manifest.json

```json
{
  "schemaVersion": "1.0",
  "generatedAt": "2026-12-07T16:00:00+08:00",
  "dataset": "MoNuSeg (RationAI), 14 对测试图",
  "samples": [
    {
      "id": "TCGA-2Z-A9J9-01A-01-TS1",
      "image": "images/TCGA-2Z-A9J9-01A-01-TS1.png",
      "mask": "masks/TCGA-2Z-A9J9-01A-01-TS1_mask.png",
      "width": 1000,
      "height": 1000,
      "split": "test",
      "sha256": {
        "image": "e5f94a36…",
        "mask": "0a39032f…"
      }
    }
  ]
}
```

规则：

- `id` = 图像文件名去掉 `.png`，且不含 `_mask`；
- `image` / `mask` 为**相对 `data/` 的路径**，统一用 `/`；
- `width` / `height` 必须与图像实际尺寸一致，且 `image` 与 `mask` 尺寸相同；
- `split` 取 `test` | `demo` | `golden`；
- `sha256` 必须与文件实际内容一致，用于跨机器校验；
- 机器可校验版本见 `docs/schemas/manifest.schema.json`。

## samples.golden.json

```json
{ "ids": ["TCGA-2Z-A9J9-01A-01-TS1"] }
```

- 只放 1–2 个 `id`，必须存在于 `manifest.json`；
- **一旦确定不许随意更换**：三个人联调、截图、汇报都用它；
- 换样本等于换基准，必须在群里说明。

## runs/ 证据目录

```
runs/
└─ <sessionId>/
   └─ <analysisId>/                  # analysis-1 / analysis-2
      ├─ analysis.json              # 该阶段的输入、工具顺序、状态
      └─ <toolName>/
         ├─ params.json             # 本次调用的参数
         ├─ result.json             # 工具输出（见 tool-contract）
         └─ artifacts/              # 掩膜、覆盖图、CSV 等
```

规则：

- `sessionId` 与 DSH 的 `--session-id` 一致；
- `analysisId` 自增，`analysis-1`、`analysis-2`……；
- `analysis.json` 记录：任务原文、使用的样本 id、工具调用顺序、最终状态（`completed` / `failed`）；
- `runs/` 进 `.gitignore`，但演示前保留一份完整产物用于截图。

## 指标边界（重要）

GT 是**逐实例标注取并集后的二值掩膜**，因此：

- 可以算：二值前景 **Dice / IoU / Precision / Recall**；
- **不能**算实例级 **AJI / PQ**，也不能据此评价“单个细胞核是否被拆对”；
- 报告里必须写明这条限制，否则结论会被质疑。

## 校验要求

`tests/check_integration.py` 至少要检查：

1. `manifest.json` 通过 `manifest.schema.json`；
2. 14 条记录与 `data/XY配对清单.csv`（原始清单）一一对应；
3. 每条记录的文件存在、尺寸一致、sha256 匹配；
4. `samples.golden.json` 的 id 都在 manifest 里。