# 今晚做了什么（未推送）

目标：把**真 agent** 接进网页，跑到能完整跑通一次为止。已完成。

## 结果

网页点「运行」→ 后端起 DSH agent（`deepseek-flash`）→ 它自己决定调
`segment → evaluate → qc → measure → report` → 约 **56 秒** 出结果。

```
[  0s] analysis/start
[  0s] tool/call pwsh
[ 12s] tool/call segment
[ 28s] tool/call evaluate
[ 36s] tool/call qc
[ 40s] tool/call measure
[ 44s] tool/call report
[ 56s] session/end completed
Dice 0.807829 / IoU 0.677612 / 核数 559 / QC 4/4 通过
```

会话：`runs/s-1796833545229/`（含 report.md、各工具 result.json、task.md）

## 改动（都在工作区，未提交、未推送）

| 文件 | 改动 |
|---|---|
| `backend/agent_runner.py` | 新增：起 `agent/run_agent.py`、流式转发日志、尾随 DSH 会话 JSONL 产生实时进度、收集指标 |
| `backend/app.py` | `/api/task` 默认走 agent；`mode: "fast"` 回落到原来的 pipeline；`/api/health` 增加 agentPython/apiKey |
| `agent/run_agent.py` | 启动前清掉 `PYTHONPATH`，否则工具子进程会继承错误的 site-packages（numpy ABI 崩溃） |
| `agent/prompts/task.md` | 写死解释器 `.venv-stardist\Scripts\python.exe`，禁止装包/搜盘，规定执行顺序与失败即停 |
| `frontend/app.js` | 订阅 `agent/log` / `agent/text`；完成时优先拉 `report.md`，没有则显示 agent 输出 |
| `frontend/index.html` | 脚本版本号 `?v=5`（防缓存） |

## 怎么启动

```powershell
cd C:\Users\20178\Desktop\dsh\_repo
$env:DEEPSEEK_API_KEY = "sk-..."
$env:DSH_AGENT_PYTHON = "C:\Users\20178\Desktop\dsh\little_demo\.venv\Scripts\python.exe"
.venv-stardist\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>，选样本 → 运行。

## 踩过的坑（按顺序）

1. 端口 8000 被旧进程占用 → 按 PID 杀掉；
2. venv 的 `python.exe` 是 launcher，从后端进程里 spawn 会报
   `Unable to create process` → 改成「基础解释器 + `PYTHONPATH` 指向 venv 的 site-packages」；
3. 系统环境里的 `DSH_HOME=C:\Users\20178\.dsh` 不可写 → 强制用仓库内 `.dsh-home`；
4. `PYTHONPATH` 泄漏给 agent 的子进程，导致工具用错 numpy → `run_agent.py` 启动前 pop 掉；
5. agent 不知道该用哪个 Python，满盘找 anaconda/wheel → 任务书写死解释器，并禁止装包；
6. `run_agent.py` 只在结束时输出，页面看起来卡住 → 尾随 `session.v3.jsonl` 推出实时 tool/call。

## 已知限制

- agent 有思考成本：空跑约 30–60 秒，比固定流水线慢 3 倍；
- 模型偶尔多调一次 `pwsh` 做确认，属正常；
- 页面没有登录/鉴权，只适合本机演示；
- `backend/session.py` 仍是未接入的骨架，可删。

## 明天

1. 合并 `main`（今晚没推），处理与前端同学的冲突；
2. 左侧改聊天（复用现在的事件流）；
3. 报告前加 agent 写的「分析」栏目（`scripts/agent_report.py` 草稿在）；
4. 分割提速（模型缓存）。

---

# 性能优化（09:00 之后）

## 结果

| 模式 | 优化前 | 优化后 |
|---|---|---|
| agent 一条任务 | 57.5 s | **28–30 s** |
| fast 固定流水线 | 18.1 s | 18.1 s（未动） |

一次优化后的实测分解：DSH 启动+思考约 8 s，命令本身约 22 s（其中 StarDist 推理 10.5 s、TF 首次导入约 6 s），收尾 <1 s。

## 改了什么

1. `scripts/run_analysis.py`（新增）：把 segment→evaluate→qc→measure→report
   在**同一个解释器里**跑完，替代 5 次独立进程；实测 46 s → 17 s。
   最后打印一行 JSON，带 `metrics`（dice/iou/nucleiCount 等）。
2. `agent/prompts/task.md`：从“逐个调 5 个工具”改成“只跑一条命令”，
   并要求直接用命令输出的 JSON 写结论，不再读文件。
3. `backend/agent_runner.py`：把样本 id 写进任务书头部，agent 不用自己去翻 manifest。

## 没采用的做法

- 让 TF/模型常驻（减少 6 s 导入）：要改工具生命周期，风险高；
- GPU 推理：要装 2.5 GB CUDA torch，超出今晚范围；
- 缓存分割结果：违反“每次运行可复现”的约定。

## 一次异常

09:27 那次运行 108 s 后以 `session ended with error` 结束，但工具指标正常
（dice 0.807829 已落盘）。回退后连续两次运行均正常，判断是模型侧一次偶发失败，
不是代码问题；若复现，查 `.dsh-home/sessions/*/session.v3.jsonl` 末尾的 error 事件。
---

# SAM 接入（12-10 下午）

## 状态

- 权重：`models/sam_vit_b_01ec64.pth`（357.7 MB）
- 依赖（装入 `.venv-stardist`）：torch 2.8.0+cpu、torchvision 0.23、opencv、
  segment-anything 1.0
- **关键**：numpy 必须锁 1.26.4。装 torch 会把它升到 2.x，TensorFlow 2.15 /
  StarDist 立刻崩（`numpy.core.umath failed to import`）。

```powershell
.venv-stardist\Scripts\python.exe -m pip install --no-deps --force-reinstall "numpy==1.26.4"
```

## 实测

| 场景 | 耗时 | 结果 |
|---|---|---|
| StarDist 单跑 | 17–20 s | Dice 0.807829 / IoU 0.677612 / 559 核 |
| SAM 单跑 | 88–107 s | Dice 0.755271 / IoU 0.606775 / 615 核 |
| 两方法对比 | 115 s | 报告两行都有数 |

SAM 的表现：召回更高（0.880 vs 0.816），精度更低（0.661 vs 0.799），
说明它切得更"满"、边界更松——答辩时可以用这个差异解释“为什么 StarDist 作基线”。

## 新命令

```powershell
.venv-stardist\Scripts\python.exe scripts\run_analysis.py `
  --input TCGA-2Z-A9J9-01A-01-TS1 --out-dir runs/xxx/analysis-1 --methods stardist,sam
```

agent 的任务书已改成：先检查 SAM 权重和依赖，齐全就跑这一条；缺就如实报告。

## 启动体验

`start.cmd` 现在会在服务起来 5 秒后**自动打开浏览器**。
---

# 三方法对比（12-10 傍晚）

## Cellpose 接入

- 权重：`models/cellpose/cpsam`（1.18 GB）
- 包：`cellpose==4.2.1`，装在 `.venv-stardist`
- **依赖澄清**：PyPI 上 cellpose 的声明是 `numpy>=1.20`，**不要求 numpy 2**。
  之前 README 里“Cellpose 4 需要 numpy≥2”的说法不准确，现在三种方法共用一个环境：
  numpy 1.26.4 + torch 2.8.0+cpu + tensorflow 2.15.1 + cellpose 4.2.1。

## 实测（同一张图 TCGA-2Z-A9J9-01A-01-TS1）

| 方法 | 耗时 | 核数 | Dice | IoU | Precision | Recall |
|---|---|---|---|---|---|---|
| StarDist | 13 s | 559 | 0.807829 | 0.677612 | 0.79935 | 0.81649 |
| SAM | 76 s | 615 | 0.755271 | 0.606775 | 0.661319 | 0.880337 |
| Cellpose | 59 s | 658 | **0.818278** | **0.692445** | 0.807525 | 0.82932 |

三方法一次跑完：**148 秒**（含 model 加载与三次推理）。

结论：Cellpose 的 Dice/IoU 最高；SAM 召回最高但精度最低（提示点更激进）；
StarDist 介于两者之间且最快。

## 命令

```powershell
.venv-stardist\Scripts\python.exe scripts\run_analysis.py `
  --input TCGA-2Z-A9J9-01A-01-TS1 --out-dir runs/xxx/analysis-1 `
  --methods stardist,sam,cellpose
```

任务书已更新：三方法可用性检查 + 这条命令 + 每种方法的时间预期。
---

# 长任务超时修复（12-10 晚）

## 问题

三方法对比约 150 秒，叠加模型加载后接近 SDK 的 shell 超时（约 300 秒）。
第一次运行就因为超时被中断，agent 自行改为后台进程才跑完——靠运气，不可靠。

## 修法

`run_analysis.py` 新增两种模式：

```powershell
# 后台启动，立即返回
python scripts/run_analysis.py --input <id> --out-dir runs/<sid>/analysis-1 --methods stardist,sam,cellpose --detach

# 轮询进度（最多 120 秒，返回 stillRunning 就再调一次）
python scripts/run_analysis.py --wait --out-dir runs/<sid>/analysis-1
```

- worker 每完成一步就把 `run-status.json` 写盘（running / completed / failed + steps）；
- `--wait` 返回码：0=完成，1=失败，2=仍在运行；
- 任务书已改成“先 detach 再 wait”，agent 不再依赖单条长命令。

## 另一个坑

排查时发现有 6 个 16:32–17:00 之间卡住的 `pip install` 进程仍在跑（累计 800+ 秒 CPU），
以及一个失败会话遗留的 `run_analysis` 在同时跑三种分割，把 CPU 抢光了。
以后遇到“跑得异常慢”，先看进程：

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Select-Object ProcessId, CreationDate, CommandLine
```

## 验证

`--detach` + `--wait` 用单方法实测：worker 13 秒完成，wait 逐条打印
segment/evaluate/qc/measure/report 并返回 completed。
## 补充：8 分钟会话的时间去哪了（12-10 21:13 那次）

- 三种分割 + 评价/测量/报告：134 秒
- 两次 `--wait` 轮询：135 秒（正常）
- **一条 `Get-Content` 批量打印 10 个结果文件：304 秒**（撞 shell 超时后被中止）

根因：`--wait` 当时只返回 `qcPassed`，agent 为了拿 Dice 才去读文件。
现在 `collect_summary()` 会汇总单方法/多方法两种目录布局，
`--wait` 输出直接带 `metrics.methods`，任务书也禁止批量 Get-Content。
---

# 架构简并（12-10 晚）

按“四层不变、层内去重”的原则做了四处合并：

| # | 动作 | 效果 |
|---|---|---|
| 1 | 删除 `backend/session.py` | 去掉 41 行 raise NotImplementedError 的死代码 |
| 2 | 新增 `scripts/summary.py` | 唯一的结果汇总函数；`run_analysis`、`agent_runner`、`agent_report` 三处共用，不再各自解释 result.json |
| 3 | 新增 `agent/runtime.py` | 唯一的运行时启动样板（HOME/DSH_HOME/PYTHONPATH + harness 构造），`run_agent.py` 与 `agent_report.py` 共用 |
| 4 | `backend/pipeline.py` 改为薄封装 | 不再自己起 5 个子进程，直接调用 `scripts/run_analysis.py`（同一套执行代码、同一种产物布局） |

## 验证

- fast 模式直跑：15 秒，7 个指标齐全，事件流正常（analysis/start → 5×(tool/call+tool/result) → session/end）；
- `agent_report.py` 实跑：分析段正常生成（三方法对比文字）；
- `run_agent.py --dry-run`：正常写出提示词。

## 没动的

- 四层边界（用户交互 / Agent 编排 / 算法 / 数据证据）；
- `report.py`（表格）与 `agent_report.py`（分析文字）并存——来源不同，不能合并；
- 产物布局统一（原计划的第 5 步）留到界面改完之后再做。