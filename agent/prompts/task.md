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

先检查三件事：

1. SAM 权重：`models/sam_vit_b_01ec64.pth` 存在且 > 300 MB；
2. Cellpose 权重：`models/cellpose/cpsam` 存在且 > 1000 MB；
3. 依赖：`.venv-stardist\Scripts\python.exe -c "import torch, segment_anything, cellpose"` 不报错。

都满足，就**分两步执行**——三方法合计约 150 秒，单条命令容易撞上 shell 超时，
所以先用 `--detach` 后台启动，再用 `--wait` 轮询：

```
# 第 1 步：后台启动，立即返回（打印 {"detached": true, ...}）
.venv-stardist\Scripts\python.exe scripts\run_analysis.py --input <样本id> --out-dir runs/<sessionId>/analysis-1 --methods stardist,sam,cellpose --detach

# 第 2 步：等待，最多 120 秒；逐条打印各工具耗时
.venv-stardist\Scripts\python.exe scripts\run_analysis.py --wait --out-dir runs/<sessionId>/analysis-1
```

- 第 2 步返回 `{"stillRunning": true}` 时，**再调用一次 `--wait`**，直到返回
  `{"status": "completed"}`；
- 返回 `{"status": "failed"}` 就如实报告，不要重跑。

若只有部分方法可用，就跑可用的那几种（例如只有 SAM：`--methods stardist,sam`），
并在最终回答里**明确说明缺哪个、为什么缺**；不要用单方法冒充对比。

时间预期：StarDist 约 20 秒，SAM 约 80–110 秒，Cellpose 约 60–90 秒。

## 完成后

- **数字以命令输出的 `metrics` 为准**：单方法时是 `dice/iou/nucleiCount`，
  多方法时在 `metrics.methods` 里按方法分组（如 `methods.stardist.dice`）
- **不要**用 `Get-Content` 批量打印多个 `result.json`——实测会触发 shell 超时，
  白等好几分钟；确需查看只读一个文件
- 用一句话总结指标，并注明 GT 是二值并集、只能算前景级指标
- **只执行必要的命令**；失败如实报告，不要尝试修环境
