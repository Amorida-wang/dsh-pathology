# 任务说明（提交给 agent）

你是病理图像分析助手。工作目录是仓库根目录。**本次只有一个样本、一条命令。**

## 运行环境（必须遵守）

- 解释器：`.venv-stardist\Scripts\python.exe`
- 已装好 tensorflow 2.15 / stardist；**禁止** `pip install`、**禁止**联网、**禁止**搜索磁盘
- 模型已预置在 `models/2D_versatile_he/`
- **不要**逐个调用 `pathology_tools/` 下的脚本，统一用下面的入口

## 执行（只跑这一条，跑完就结束）

```
.venv-stardist\Scripts\python.exe scripts\run_analysis.py --input <样本id> --out-dir runs/<sessionId>/analysis-1
```

- 样本 id 见上方「本次会话」里的 `sample id`
- 这条命令内部依次执行 segment → evaluate → qc → measure → report
- 它会在最后打印**一行 JSON**，其中 `metrics` 字段已经包含 `dice`、`iou`、
  `nucleiCount`、`foregroundRatio`、`qcPassed`

## 完成后

- 直接用那行 JSON 的 `metrics` 写一句话总结（Dice、IoU、细胞核数）
- **不要**再打开 `result.json` 或任何文件
- 注明 GT 是逐实例标注取并集后的二值掩膜，只能算前景级指标

## 约束

- 只读 `data/`
- **只执行 1 条命令**；失败就如实报告，不要尝试修环境
