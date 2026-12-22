# 交接说明：把这份文件给 GPT，让它写 PPT 正文和讲稿

> 用途：本文件包含项目全部事实、每页要求、讲者分工和红线。请 GPT 按此输出**逐页要点 + 讲稿**。
> 不要在正文里出现本文件的表格结构；下面的“事实清单”是给你引用用的。

---

## 0. 给 GPT 的任务要求

- 项目：本科生医学影像 AI 课程作业，做的是一个**病理图像细胞核分割智能体**（MoNuSeg），三人小组（数据+集成 / 算法 / 前端），汇报约 **12 分钟、14 页**。
- 请输出：**每页的 PPT 要点（bullets）+ 讲者讲稿 + 配图建议**。
- 格式：

```
## 第 N 页 — 标题
**讲者**：A/B/C
**页面要点**
- 不超过 5 条，每条不超过 18 个字
**讲稿**（约 X 秒，第一人称口语，60–120 字）
……
**配图建议**：……
```

- 全篇简体中文。
- 讲稿要口语化、能直接念，不要照读要点，不要“大家好今天我汇报”这种空话。
- **所有数字只能来自本文件的“事实清单”**，不确定就写“待确认”，不要编。
- 不要写：聊天式界面（未做）、GPU（没有）、AJI/PQ（没算）、会话历史（未做）。

---

## 1. 项目一句话

用 DeepSeek Harness（DSH）SDK 把 agent 接进一个病理分析流程：用户选样本、说要求，
agent 调 StarDist / SAM / Cellpose 三种分割工具，完成评估、质控、测量并生成可追溯报告；
界面实时显示执行过程和结果，报告上方有一段由 agent 撰写的分析文字。

---

## 2. 三人分工与讲稿归属

| 讲者 | 角色 | 负责页 | 总时长 |
|---|---|---|---|
| A（数据 + 集成） | 数据层、后端、agent 接入 | 1–7 | ≈ 4.5 分钟 |
| C（算法） | 三种分割方法、指标 | 8–10 | ≈ 3.2 分钟 |
| B（前端） | 界面、演示、总结 | 11–12、14 | ≈ 4 分钟 |
| 三人 | 13（各一条踩坑） | 13 | ≈ 0.8 分钟 |

---

## 3. 14 页大纲（每页必须有这些内容）

| # | 标题 | 必须覆盖 | 讲者 |
|---|---|---|---|
| 1 | 封面 | 项目名、副标题、三人姓名、课程 | A |
| 2 | 背景与问题 | MoNuSeg 做什么；人工标注贵；**为什么需要 agent 而不只是脚本** | A |
| 3 | 我们做了什么（总览） | 一句话流程；界面三栏截图 | A |
| 4 | 四个设计原则 | 契约先行、四层分离、可追溯（result.json+sha256）、诚实（数字归脚本/文字归 agent） | A |
| 5 | 系统架构 | 四层框图；层间接口（REST + SSE）；每层代表文件 | A |
| 6 | Agent 是怎么接进来的 | DSH SDK + sdk-minimal profile；会话 JSONL；task.md 约束；用户指令优先 | A |
| 7 | 数据层与评价口径 | 14 对测试样本；manifest sha256；**GT 是二值并集→只能前景级指标**；四项 QC | A |
| 8 | 三种分割算法 | StarDist 基线 / SAM 苏木精点提示(1105 prompts) / Cellpose CPSAM；统一后端接口 | C |
| 9 | 结果与对比 | 三方法指标表；一张叠加图；三条结论 | C |
| 10 | 工程亮点 | detach+wait 抗超时；单进程 runner 46s→17s；numpy 1.26.4 锁版本；启动器自动选端口 | C |
| 11 | 界面与交互 | 三栏布局；图像视口与缩放；报告上方 agent 分析段；指标卡 | B |
| 12 | 现场演示 | 单方法 30 秒 → 三方法 3 分钟 → 报告+分析段；留录屏备份 | B |
| 13 | 我们踩过的坑（每人一条） | A：单方法报告全空；C：numpy 2 冲垮 StarDist；B：长任务撞 shell 超时 | 三人各 15 秒 |
| 14 | 局限与总结 | 只有 14 张；CPU 慢；无 AJI/PQ；聊天化未做；一句结论 | B |

**交接点**：6→7（你）；7→8（交给算法）；10→11（交给前端）；12→13（三人接力）。

---

## 4. 事实清单（数字只能用这里的）

### 数据集

- MoNuSeg，**14 对**测试样本，每张 **1000×1000** H&E 图像
- 平均前景占比 **0.2157**（`data/dataset-stats.json`）
- 每个样本有 sha256 记录在 `data/manifest.json`
- **GT 是逐实例标注取并集后的二值掩膜** → 只能算前景级 Dice/IoU/Precision/Recall，**不能算 AJI/PQ**

### 三种方法（同一样本 TCGA-2Z-A9J9-01A-01-TS1）

| 方法 | 核数 | 前景占比 | Dice | IoU | Precision | Recall | 面积均值(px) | 耗时 |
|---|---|---|---|---|---|---|---|---|
| StarDist（基线） | 559 | 0.231129 | 0.807829 | 0.677612 | 0.79935 | 0.81649 | 413.469 | 10–13 秒 |
| SAM（Our） | 615 | 0.301216 | 0.755271 | 0.606775 | 0.661319 | 0.880337 | 489.782 | 56–88 秒 |
| Cellpose | 658 | 0.232384 | 0.818278 | 0.692445 | 0.807525 | 0.82932 | 353.167 | 55–86 秒 |

结论三句话：
1. **Cellpose 的 Dice/IoU 最高**（0.8183 / 0.6924）；
2. **SAM 召回最高（0.880）但精度最低（0.661）**，原因：1105 个苏木精提示点偏激进；
3. StarDist 最快（10–13 秒），且是不需要提示的自动方法。

### 参数

- StarDist：`2D_versatile_he`，probThreshold 0.69，nmsThreshold 0.3
- SAM：`sam_vit_b_01ec64.pth`（ViT-B），minDistance 7，peakThreshold 0.22，minArea 40，maxArea 1400，promptCount 1105，candidateCount 795
- Cellpose：`cpsam`（1.18 GB），diameter 30，flowThreshold 0.4，cellProbThreshold 0.0，minSize 15

### 耗时（实测）

- 单方法（StarDist）：**13–20 秒**（fast 模式 15 秒）
- 三方法一次跑完：**134–156 秒**（StarDist 10–13s + SAM 56–88s + Cellpose 55–86s）
- 三方法整轮对话（含 agent 检查/核对）：**4 分 51 秒**（291 秒）
- 单轮 agent 会话（StarDist）：约 30–40 秒

### 单项 QC（4 条）

`nonEmpty` / `countInRange`（50–3000）/ `foregroundRatioInRange`（0.02–0.6）/ `noOversizedObject`（maxArea 3000px）

### 系统架构（四层）

1. **用户交互**：`frontend/`（index.html / app.js / viewer.js / style.css）
2. **Agent 编排**：`backend/app.py`（REST + SSE）、`backend/agent_runner.py`、`backend/pipeline.py`（fast 模式）、`agent/run_agent.py`、`agent/prompts/task.md`
3. **算法**：`pathology_tools/`（segment / evaluate / qc / measure / report + backend_stardist / backend_sam / backend_cellpose）
4. **数据与证据**：`data/manifest.json`、`runs/<session>/analysis-1/<tool>/result.json` + artifacts + sha256、`docs/*-contract.md`

主要接口：
- REST：`POST /api/task`（提交指令）、`GET /api/sessions/{id}`（状态+指标）、`GET /api/sessions/{id}/notes`（分析段）、`GET /api/artifacts/...`（产物）
- SSE 事件：`analysis/start`、`tool/call`、`tool/result`、`agent/log`、`agent/text`、`agent/notes`、`session/end`

### Agent 事实

- 基于 DeepSeek Harness SDK，profile `sdk-minimal`，provider `deepseek-official`，model `deepseek-flash`
- 会话以 JSONL 持久化（每步 tool/call、tool/result 都有记录）
- `task.md` 是行为规则：①用户指令优先 ②查权重/依赖，缺就如实说 ③默认命令与三方法命令 ④禁止批量读文件
- **报告表格与指标由脚本生成**（`pathology_tools/report.py` 等）；**报告上方的分析段落由 agent 生成**（`scripts/agent_report.py`），agent 只能引用脚本给的 JSON 事实，**不参与数值计算**

### 踩过的四个坑（第 13 页用）

1. **单方法报告全空**：`report.py` 只认双方法对比参数，单方法跑完表格全是 `—` → 加“单方法分支”直接扫 result.json
2. **numpy 2 冲垮 StarDist**：装 torch 时把 numpy 升到 2.0.2，TensorFlow 2.15/StarDist 报 `numpy.core.umath failed to import` → 锁回 numpy 1.26.4
3. **长任务撞 shell 超时**：三方法 ~150 秒，第一次运行被 300 秒超时杀掉；还发现 6 个卡住的 pip 进程在抢 CPU → 改成 `--detach` 后台启动 + `--wait` 轮询
4. **任务书太死**：模板写“只跑一条命令”，用户要两种方法时 agent 只跑一种 → 改成“用户指令优先 + 缺什么如实说”

---

## 5. 红线（写正文时必须遵守）

1. **不能编数字**；只能引用第 4 节。
2. 结果页**必须**写：GT 是二值并集，只能算前景级指标，不能算 AJI/PQ。
3. 不能说 agent 计算了指标或写了表格；正确说法是：**指标由脚本计算，分析段由 agent 撰写**。
4. 不能声称有：聊天式界面、GPU 加速、AJI/PQ、会话历史 UI。
5. 不能说“现场演示一定成功”；建议写“录屏备份”。
6. 讲稿里出现“我们不会手写代码”时，落点是：**会设计、会验证、会追问**（这是课程作业的主题之一）。

---

## 6. 可能被老师追问的问题（正文不用写，讲到时心里要有数）

- **“报告文字是 report.py 生成的吧？”** → 表格和数字是脚本；上方分析段是 agent 写的，但只引用脚本给的 JSON 事实。
- **“为什么用 agent？直接用脚本不行吗？”** → 脚本负责确定性计算，agent 负责理解和编排：能按用户要求换方法、调参数、缺依赖时如实说。
- **“为什么 SAM 精度低？”** → 1105 个提示点偏激进，召回高（0.88）精度低（0.66）。
- **“为什么只有 14 张？”** → MoNuSeg 官方测试集就是 14 对。
- **“能直接临床用吗？”** → 不能，是课程原型，没有外部验证。

---

## 7. 可引用素材（仓库内）

- `docs/figures/architecture.png` — 五层架构图（黑白，2400×1350）
- `docs/dev-notes.md` — 耗时、踩坑、参数记录
- `docs/*-contract.md` — 数据/工具/接口契约
- `runs/three-test/analysis-1/report/artifacts/report.md` — 三方法报告样例
- 界面截图：需要对方自己截（三栏 + 报告 + 分析段）

---

## 8. 备用页（不计入 12 分钟）

- 备份 A：接口契约 + 事件类型
- 备份 B：参数默认值表

## 9. 如果只有 8 分钟

删第 10 页、第 11 页并入演示、第 13 页只留一条、第 14 页保留 → 约 9 页。

---

## 10. 补充实验（12-22 已做完，数字以 `docs/experiments.md` 为准）

三个实验已完成，PPT 结果页请用**全测试集**数字：

| 方法 | Dice (mean±std) | IoU (mean±std) | Precision | Recall | 平均单张耗时 |
|---|---:|---:|---:|---:|---:|
| StarDist | 0.7958±0.0435 | 0.6629±0.0589 | 0.8659±0.0392 | 0.7424±0.0823 | 2.4 s |
| SAM | 0.6978±0.0728 | 0.5401±0.0824 | 0.6269±0.0809 | 0.8033±0.1046 | 80.5 s |
| Cellpose | 0.8271±0.0298 | 0.7062±0.0426 | 0.8406±0.0616 | 0.8209±0.0614 | 78.8 s |

- 结论修正：**Cellpose 平均最好、StarDist 精度最高最快、SAM 全测试集最差**；
  单样本“SAM 召回最高”在全量上不成立（Cellpose 0.8209 > SAM 0.8033）。
- Agent 能力验证（4 个用例）全部符合预期，分析段引用的 8 个数字与脚本指标精确一致。
- SAM minDistance 扫描（3/5/7/10/14）证实：提示点越多，Recall 越高（r=+0.91）、Precision 越低（r=−0.89）。

