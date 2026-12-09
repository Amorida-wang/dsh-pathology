# medical_agent

病理细胞核分割与定量分析的 Agent 演示工程。三人分工、契约先行。

## 目录与归属

```
medical_agent/
├─ data/                  [数据] 数据集、索引、golden sample
├─ scripts/               [数据] build_manifest.py 等
├─ tests/                 [共享] smoke_test.py
├─ docs/                  [共享] 三份契约 + JSON Schema
├─ pathology_tools/       [算法] segment / measure / qc / evaluate / report
├─ agent/                 [数据] 编排层：任务说明与 profile
├─ backend/               [前端] FastAPI，封装 DSH SDK
├─ frontend/              [前端] 单页应用
└─ runs/                  [数据] 运行时证据，gitignore
```

## 先读

1. [docs/contracts.md](docs/contracts.md)
2. [docs/data-contract.md](docs/data-contract.md)
3. [docs/tool-contract.md](docs/tool-contract.md)
4. [docs/api-contract.md](docs/api-contract.md)

## 快速开始

```bash
# 1. 校验数据与索引
python scripts/build_manifest.py
python tests/smoke_test.py

# 2. 跑一个工具（需要 pillow）
python pathology_tools/evaluate.py --input data/masks/X_mask.png \
    --mask data/masks/X_mask.png --out-dir runs/demo/analysis-1/evaluate

# 3. 起后端与页面
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app:app --port 8000
```

## 原则

- 契约是唯一真相：先改文档，再改代码；
- 不许跨层直连：前端不 import 算法，算法不写 `data/`；
- 联调只用 `data/samples.golden.json` 里的样本。