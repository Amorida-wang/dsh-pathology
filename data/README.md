# data/ 说明

## 来源与许可

- **权威来源**：`D:/Desktop/MoNuSeg_学生数据包/`（官方学生数据包，14 对 PNG）。
- `scripts/import_official_package.py` 按官方 `XY配对清单.csv` 复制 X/Y 并生成契约 manifest，
  复制后逐文件复核 sha256；本目录现有 14 对图像/掩膜与该包逐字节一致。
- 数据包说明见 `README_X与Y说明.txt`，许可与引用见 `原有数据来源与许可说明.md`
  （RationAI/MoNuSeg，CC BY-NC-SA 4.0）。
- 官方学生数据包是唯一评价口径；早期栅格化脚本已移除。
- 仅供课程/研究演示使用；引用请遵循 MoNuSeg 数据集的许可与引用要求。

## golden sample

`data/samples.golden.json` 固定为 `TCGA-2Z-A9J9-01A-01-TS1`，三人联调一律使用此样本。

## 指标边界（重要）

GT 是逐实例标注取并集后的二值掩膜，因此：

- 可以算：二值前景 Dice / IoU / Precision / Recall；
- 不能算：实例级 AJI / PQ，也不能据此评价单个细胞核是否被拆对；

报告必须写明这条限制。
