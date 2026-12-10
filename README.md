# dsh-pathology

病理细胞核分割与定量分析的 Agent 演示工程。三人分工、契约先行。

## 目录与归属

```
dsh-pathology/
├─ README.md                        [共享] 5 分钟上手：环境、命令、目录约定
├─ .gitignore
├─ docs/                            [共享] 契约 = 唯一真相 + JSON Schema
│  ├─ integration.md                 [共享] 数据/算法/交互三层对接说明
│  └─ fixtures/                      [前端] 无后端联调静态数据（脚本生成）
├─ data/                            [数据] 14 对 PNG / GT / manifest / golden sample
├─ scripts/import_official_package.py [数据] 从官方数据包导入 14 对 PNG/GT 并生成 manifest
├─ pathology_tools/                 [算法] segment / measure / qc / evaluate / report
│  ├─ common.py                     契约 CLI、result.json、manifest、后端注册表
│  ├─ backend_stardist.py           SOTA 基线：StarDist 2D_versatile_he
│  ├─ backend_sam.py                Our：苏木精点提示 + SAM ViT-B 精修
│  └─ backend_cellpose.py           第三方法：Cellpose CPSAM（纯自动）
├─ agent/                           [数据] DeepSeekHarness 编排提示词与 profile
├─ backend/  frontend/              [前端] 规划中；当前用 docs/fixtures 无后端联调
├─ models/                          [算法] 本地权重缓存，gitignore
├─ runs/                            [数据] 运行证据，gitignore
├─ tests/test_contracts.py          [共享] result schema 与产物契约断言
└─ tests/check_integration.py       [共享] 数据层 + 算法层 + fixtures 握手检查
```

## 环境

- 基础环境：`D:\anaconda\envs\monuseg`（Python 3.11，numpy/PyTorch/skimage/OpenCV 已就绪）。
- 算法依赖：`pip install stardist segment-anything jsonschema tensorflow-cpu==2.15.1`。
- 项目内 `.venv` 由 `--system-site-packages` 创建，用于隔离 TensorFlow；
  若 `.venv` 可用，优先用 `.venv/Scripts/python.exe` 运行 StarDist。
- 权重（已预置在 `models/`，工具运行时不联网）：
  - `sam_vit_b_01ec64.pth`（SAM ViT-B，约 358 MB）
  - StarDist `2D_versatile_he`（已缓存）
  - `cellpose/cpsam`（Cellpose CPSAM，约 1.1 GB；从 hf-mirror 下载后本地加载）
- 解释器分工：StarDist 用 `.venv/Scripts/python.exe`（numpy 1.26.4 + TensorFlow 2.15）；
  SAM / Cellpose 用主环境 `python`（numpy 2.2.6）。产物结构一致，交互层无感。

## 启动 Web 应用（推荐）

```powershell
# 1. 配置（只需一次）：复制 .env.example 为 .env，填入 DEEPSEEK_API_KEY
#    .env 已被 gitignore，不会进入仓库
copy .env.example .env

# 2. 启动：双击 start.cmd，或
.\start.cmd
```

浏览器打开 <http://127.0.0.1:8000>，选样本 → 运行。

- 有 `DEEPSEEK_API_KEY`：走 **agent 模式**（模型决定调哪些工具，约 30–60 秒）
- 没有 key：自动回落到 **fast 模式**（固定流水线，约 20–30 秒），页面会提示

`start.cmd` 会读取 `.env`，并自动使用 `.venv-stardist` 解释器。

## 快速开始

```bash
# 1. 自检：契约断言 + 三层握手（数据校验已并入握手检查）
python tests/test_contracts.py
python tests/check_integration.py

# 2. SOTA 基线（StarDist）
python pathology_tools/segment.py --input TCGA-2Z-A9J9-01A-01-TS1 \
  --out-dir runs/demo/analysis-1/stardist \
  --params method=stardist --params probThreshold=0.69 --params nmsThreshold=0.3

# 3. Our（SAM）
python pathology_tools/segment.py --input TCGA-2Z-A9J9-01A-01-TS1 \
  --out-dir runs/demo/analysis-1/sam \
  --params method=sam --params peakThreshold=0.3 --params minDistance=7 --params maxArea=1000

# 4. 评价 / 测量 / 质控 / 报告：见 pathology_tools/README.md 与 agent/prompts/task.md

# 5. 前端无后端联调数据 + 算法结果可视化（自包含 HTML）
python scripts/make_fixtures.py
python scripts/make_visual_report.py --run-dir runs/verify/analysis-1

# 6. 一键跑三方法（StarDist / SAM / Cellpose）完整比较（需权重就位）
python scripts/run_comparison.py --run-root runs/verify

# 7. 已有分割产物时，只重跑评价/报告/可视化/fixtures
python scripts/run_comparison.py --run-root runs/verify --reuse-segment
```

## 原则

- 契约是唯一真相：先改文档，再改代码；
- 不许跨层直连：前端不 import 算法，算法不写 `data/`；
- 联调只用 `data/samples.golden.json` 里的样本；
- GT 是实例并集二值掩膜，只算二值 Dice/IoU，不算 AJI/PQ。
