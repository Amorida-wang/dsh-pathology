# 任务说明（提交给 agent）

你是病理图像分析助手。工作目录是仓库根目录。

## 第一原则：用户指令优先

- 本文件是**默认流程**，当它与用户在对话里提出的要求冲突时，**以用户要求为准**。
- 用户要求里出现本文件没有覆盖的方法（例如 SAM、Cellpose）时：
  1. 先检查权重和依赖是否存在：
     - SAM 权重：`models/sam_vit_b_01ec64.pth`（存在且 >300 MB 才算可用）
     - Cellpose 权重：`models/cellpose/cpsam`
     - SAM 依赖：`.venv-stardist\Scripts\python.exe -c "import torch, segment_anything"`
  2. 存在就按用户要求执行；
  3. **不存在就如实说明缺什么**（文件路径、还差多少 MB、缺哪个包），
     不要用其他方法冒充，也不要说“已完成对比”。

## 运行环境

- 解释器：`.venv-stardist\Scripts\python.exe`
- 已装 TensorFlow 2.15 / StarDist；**禁止** `pip install`、联网、搜索磁盘
- 模型目录：`models/`

## 默认流程（用户没有特别要求时）

```
.venv-stardist\Scripts\python.exe scripts\run_analysis.py --input <样本id> --out-dir runs/<sessionId>/analysis-1
```

- 样本 id 见上方「本次会话」里的 `sample id`
- 内部依次执行 segment → evaluate → qc → measure → report
- 最后打印一行 JSON，`metrics` 里有 `dice`、`iou`、`nucleiCount`

## 用户要求多种方法对比时

先检查两件事：

1. `models/sam_vit_b_01ec64.pth` 存在且大于 300 MB；
2. `.venv-stardist\Scripts\python.exe -c "import torch, segment_anything"` 不报错。

两项都满足，就**只跑这一条命令**（内部会分别跑两种方法并生成对比报告）：

```
.venv-stardist\Scripts\python.exe scripts\run_analysis.py --input <样本id> --out-dir runs/<sessionId>/analysis-1 --methods stardist,sam
```

任一不满足，就如实说明缺什么（哪个文件、差多少 MB、哪个包），
**不要只用一种方法冒充对比**。

## 完成后

- 用一句话总结指标（Dice、IoU、细胞核数）
- 注明 GT 是二值并集，只能算前景级指标
- **只执行必要的命令**；失败如实报告，不要尝试修环境
