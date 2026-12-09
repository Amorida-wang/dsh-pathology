# 分层对接说明：数据层 / 算法层 / 编排层 / 交互层

本文只写**层与层之间怎么接**。各层内部实现自行决定，但跨界字段以本文和
`docs/{data-contract,tool-contract,api-contract}.md` 为准。

## 1. 分层职责与边界

| 层 | 拥有目录 | 对外只暴露 | 禁止 |
|---|---|---|---|
| 数据层 | `data/` | `manifest.json` 的 `samples` 投影（`GET /api/samples`）、原图/GT 文件 | 算法层不得写 `data/`；不得改样本 id / sha256 |
| 算法层 | `pathology_tools/`、`models/`、`scripts/` | 5 个 CLI + `result.json` | 不写 `data/`、不写别的工具目录、不联网 |
| 编排层 | `agent/prompts/task.md`，DeepSeekHarness 在 `backend/session.py` | 工具调用顺序、状态、`tool/result` 事件 | 不 import 算法源码，只读 `result.json` |
| 交互层 | `backend/app.py`、`frontend/` | REST / SSE / artifact 读取与渲染 | 不解析掩膜、不重算指标 |

## 2. 数据流

```text
前端 POST /api/task
  → backend/session.py (DeepSeekHarness)
  → 从 manifest 选样本（默认 samples.golden.json.ids[0]）
  → CLI: segment(stardist) / segment(sam)
  → CLI: evaluate / measure / qc / report
  → SSE tool/result（原样带 artifacts 数组）
  → 前端指标表 + 取 artifact URL 渲染报告与对比图
```

## 3. 数据层 → 算法层：字段映射

- `GET /api/samples` 返回 `manifest.json.samples` **原样**，字段保持不变：
  `id, image, mask, width, height, split, sha256.image, sha256.mask`。
  算法层 `find_sample()` 硬依赖 `id` 和 `schemaVersion: "1.0"`。
- `--input` 两种形式：
  - **样本 id**（推荐，由 harness 从 `/api/samples` 取）→ 内部解析为 `data/<image>`；
  - 存在的文件路径（仅用于跨样本复核，如官方数据包直读）。
- `--mask` **由 harness 从 manifest 解析**并显式传入，算法层不自动推导：
  例：`TCGA-2Z-A9J9-01A-01-TS1` → `data/masks/TCGA-2Z-A9J9-01A-01-TS1_mask.png`。
- 默认样本：`data/samples.golden.json.ids[0]`。
- 完整性：数据层导入时按 `sha256` 校验 image/mask；任何替换后必须重跑
  `python tests/check_integration.py` 与 `runs/verify` 链路。
- 样本 id 是 TCGA 字符串，不要改成数字编号。

## 4. 算法层 → 编排层 → 交互层：字段映射

**CLI**：`python pathology_tools/<tool>.py --input ... --out-dir ... [--mask ...] [--params k=v ...]`
退出码 0/2/3；失败也写 `result.json`（`ok:false` + `error`），不许静默。

**result.json**：顶层 `additionalProperties: false`，字段固定为
`schemaVersion, ok, tool, startedAt, finishedAt, durationMs, params, input,
artifacts, metrics, warnings, error`。`artifacts[].path` 必须相对 `--out-dir` 且以
`artifacts/` 开头（schema 已用 `^artifacts/` 堵住 `..`）。

**SSE tool/result 必须原样透传 artifacts**，不能只发 ok/metrics/durationMs：

```json
{
  "sessionId": "…", "analysisId": "…", "tool": "report",
  "ok": true, "metrics": {...}, "durationMs": 123,
  "artifacts": [{"kind": "report", "path": "artifacts/report.md", "sha256": "…"}]
}
```

**artifact URL 拼接**（前端只需这一条规则）：

```js
const a = evt.artifacts.find(x => x.kind === 'report');
const url = `/api/artifacts/${sessionId}/${analysisId}/${evt.tool}/${a.path}`;
// → /api/artifacts/verify/analysis-1/report/artifacts/report.md
```

- 报告走文件，不走事件字段：禁止 `reportMarkdown`；禁止把 `assistant/text` 当报告正文。
- 对比图已在 `report/result.json` 登记为
  `{"kind":"comparison","path":"artifacts/comparison.png"}`，同一规则可取。
- 指标表字段：`dice / iou / precision / recall`（evaluate）、`nucleiCount /
  foregroundRatio`（segment）、`objectCount / areaMean / areaP50`（measure）。
- 三种分割后端都通过同一 `segment` 工具暴露，交互层无需区分：
  `method=stardist`（SOTA）、`method=sam`（Our，提示式）、`method=cellpose`（第三方法，CPSAM 纯自动）。
  `result.json.metrics.method` 与 `params.resolvedMethod` 标明具体方法；
  解释器差异（StarDist 用 `.venv` 的 numpy<2，SAM/Cellpose 用主环境 numpy≥2）由编排层处理，
  产物结构完全一致。
- **GT 是二值掩膜，只能算 Dice/IoU/Precision/Recall，不能算 AJI/PQ**；
  这条已逐字写进报告正文并由测试锁定。

## 5. 后端 artifact 接口要求

路由：`GET /api/artifacts/{sessionId}/{analysisId}/{toolName}/{path:path}`

- `path` 必须匹配 `^artifacts/`、禁止 `..`，解析后仍须位于
  `runs/<sessionId>/<analysisId>/<toolName>/` 内；
- `Content-Type`：`*.md` → `text/markdown; charset=utf-8`，`*.png` → `image/png`；
- 缺失返回 `404 { "code": "ARTIFACT_NOT_FOUND", "message": "…" }`。

## 6. 标准执行序列（harness）

1. `segment method=stardist` → `runs/<sid>/<aid>/stardist`（用 `.venv` 解释器）
2. `segment method=sam` → `runs/<sid>/<aid>/sam`（主环境；`peakThreshold=0.3`, `minDistance=7`, `maxArea=1000`）
3. `segment method=cellpose` → `runs/<sid>/<aid>/cellpose`（主环境；`diameter=30`, `cellProbThreshold=0`）
4. 三个方法各自 `evaluate binary.png` vs `data/<mask>`，`referenceName=gt`
5. `evaluate` SAM 与 Cellpose 的 `binary.png` vs StarDist 的 `binary.png`，`referenceName=sota`
6. `measure` + `qc` 分别作用于三个方法的 `instances.png`
7. 可选：`python scripts/make_comparison_figure.py ... --third <cellpose binary> --third-name Cellpose --out runs/<sid>/<aid>/comparison.png`
8. `report` 汇总，传 `thirdName / thirdResult / evalThird / measureThird / compareThirdResult / compareThirdOur`，
   以及可选 `comparisonImage=runs/<sid>/<aid>/comparison.png`
9. 发 `session/end`

一键复跑（已保留分割产物时）：
`python scripts/run_comparison.py --run-root runs/verify --reuse-segment`
只重跑评价/测量/质控/五联图/报告/fixtures，不重复消耗 GPU/CPU 分割时间。

## 7. 前端无后端联调

`docs/fixtures/` 已由 `scripts/make_fixtures.py` 生成：
`samples.json`（= `GET /api/samples`）、`session.json`、`events.jsonl` / `events.sse`、
`report.md`、`comparison.png`、`artifacts_index.json`（URL → 本地文件）。
前端把 fetch 地址从 fixture 换成 `/api/…` 即可，字段不变。

## 8. 常见坑

- `artifacts[].path` 写成裸 `report.md` 会被 schema pattern 拒绝，必须 `artifacts/report.md`。
- `tool/result` 漏传 `artifacts` → 前端永远拿不到报告 URL。
- 对比图若留在 run 根目录（如 `comparison.png`）而没登记成 artifact，artifact 接口取不到。
- `instances.png` 是 uint16 实例标签图，**不能**直接作为展示图；展示用二值掩膜或 `comparison.png`。
- SAM 是「苏木精点提示 + SAM 精修」的提示式方法，不是纯自动分割。
- `referenceName=sota` 的指标是两方法前景一致性，不是对 GT 的精度。

## 9. 握手检查与变更流程

```bash
python tests/check_integration.py    # 数据层 + 算法层 + fixtures 三层一次性校验（含数据契约）
python tests/test_contracts.py       # 契约断言
```

契约变更顺序：`docs/` 契约 → `docs/schemas/result.schema.json` → `tests/` →
同步桌面共享副本 → 重跑上面三条 → 重新生成 fixtures 和 visualization。
