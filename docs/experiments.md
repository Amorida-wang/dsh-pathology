# 补充实验（2026-12-22）

针对 PPT 反馈补做的三个实验。脚本、原始数据路径都列在每节末尾，数字都能回溯到 `result.json`。

---

## 实验一：全测试集对比（14 样本 × 3 方法）

命令：

```powershell
.venv-stardist\Scripts\python.exe scripts\run_benchmark.py --out runs\benchmark\analysis-1
```

同一进程跑完 14 个样本（模型只加载一次），每个样本三种方法都做 segment → evaluate → measure。

| 方法 | Dice (mean±std) | IoU (mean±std) | Precision | Recall | 核数 | 平均单张耗时 |
|---|---:|---:|---:|---:|---:|---:|
| StarDist | 0.7958±0.0435 | 0.6629±0.0589 | **0.8659±0.0392** | 0.7424±0.0823 | 424.1±148.1 | **2.4 s** |
| SAM | 0.6978±0.0728 | 0.5401±0.0824 | 0.6269±0.0809 | 0.8033±0.1046 | 539.1±134.9 | 80.5 s |
| Cellpose | **0.8271±0.0298** | **0.7062±0.0426** | 0.8406±0.0616 | **0.8209±0.0614** | 523.1±139.8 | 78.8 s |

\* StarDist 第一张含模型加载约 12 秒；之后每张 1–4 秒。SAM/Cellpose 耗时是单张推理时间，不含模型加载。

**结论（与单样本不同的地方要注意）**

1. **Cellpose 平均 Dice/IoU/Recall 最高**，方差也最小（0.0298），最稳；
2. **StarDist 精度最高、最快**（2.4 秒/张），Dice 只比 Cellpose 低 0.03；
3. **SAM 在全测试集上最差**（Dice 0.6978，方差 0.0728 最大）。之前单样本上“SAM 召回最高”的印象在全量数据上**不成立**（Cellpose 召回 0.8209 > SAM 0.8033）；PPT 里要改成“SAM 单样本召回较高，但全测试集三项均值最低”；
4. 耗时差距悬殊：StarDist 秒级，SAM/Cellpose 约 80 秒/张。

数据：`runs/benchmark/analysis-1/benchmark.md`（表）、`benchmark.json`（每样本每方法一行 + mean±std）。

---

## 实验二：Agent 执行能力验证

命令（用装有 `deepseek_harness` 的解释器）：

```powershell
python scripts\run_agent_tests.py
```

走的是和网页后端同一条链路：`runs/<sid>/task.md`（会话头 + 用户指令 + 任务书）→ `agent/run_agent.py`。

| 用例 | 指令 | 实际方法 | 报告 | finish | 用时 |
|---|---|---|---|---:|---:|
| single | 只使用 StarDist | 仅 StarDist（`segment/`） | 有 | completed | 45.7 s |
| two | 对比 StarDist 和 SAM | 仅 StarDist + SAM（未跑 Cellpose） | 有 | completed | 195.8 s |
| three | 用三种方法 | 三种全跑 | 有 | completed | 217.4 s |
| missing | 用 Cellpose 分割 | 无产物 | 无 | completed | 68.9 s |

- **single / two / three**：agent 严格按用户点的方法数执行，没有“多跑”或“少跑”；
- **missing**：把 `models/cellpose/cpsam` 临时改名为 `cpsam.hidden` 模拟缺权重，agent 回答：
  > 无法用 Cellpose 完成分割与报告：Cellpose 后端必需的权重文件 `models/cellpose/cpsam` 不存在……依赖正常（`torch 2.8.0+cpu`、`segment_anything`、`cellpose` 均可导入）。按要求未用 StarDist 或 SAM 冒充，也未生成分割产物和报告。
  运行结束后权重已自动恢复（脚本 finally 里改名回来）；
- **分析一致性**：对 three 用例生成的 `agent-notes.md` 做数值比对——文中引用的 8 个数字
  （658 / 615 / 559 / 0.818278 / 0.692445 / 0.880337 / 0.661319 / 1105）
  **全部与脚本指标精确匹配，没有未匹配数字**（`notes-check.json`）。

证据：`runs/agent-tests/results.json`、`runs/agent-tests/results.md`、`runs/agent-tests/notes-check.json`；
每个用例的 `runs/at-<key>-<tag>/task.md`、`session.json`、`agent.log`、`analysis-1/report/artifacts/report.md` 都在。

---

## 实验三：SAM 的 minDistance 敏感性（golden 样本）

命令：

```powershell
.venv-stardist\Scripts\python.exe scripts\run_sam_sweep.py --sample TCGA-2Z-A9J9-01A-01-TS1 --distances 3,5,7,10,14
```

只改 `minDistance`，`peakThreshold=0.22 / minArea=40 / maxArea=1400` 不变：

| minDistance | 提示点数 | 核数 | Dice | IoU | Precision | Recall | 耗时 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 1200 | 630 | 0.7687 | 0.6243 | 0.6809 | 0.8825 | 84.9 s |
| 5 | 1200 | 648 | 0.7583 | 0.6107 | 0.6619 | 0.8876 | 67.1 s |
| 7 | 1105 | 615 | 0.7553 | 0.6068 | 0.6613 | 0.8803 | 66.5 s |
| 10 | 790 | 572 | **0.7679** | **0.6232** | 0.6918 | 0.8627 | 46.9 s |
| 14 | 573 | 491 | 0.7488 | 0.5985 | **0.7120** | 0.7897 | 37.1 s |

提示点数与各指标的 Pearson r：

| 指标 | r | 解释 |
|---|---:|---|
| Recall | **+0.9136** | 提示点越多 → 召回越高 |
| Precision | **−0.8905** | 提示点越多 → 精度越低（误检多） |
| Dice | +0.4206 | 基本持平，0.749–0.769 之间波动 |

**结论**：之前“提示点过密导致高召回、低精度”的解释被实验证实；
`minDistance=7` 并不是该样本 Dice 最优（3 和 10 略高，但差距约 0.013，属噪声量级）；
`minDistance≤5` 时候选点数被 `maxPoints=1200` 截断，两者提示点数相同（提示点数上限生效）。

数据：`runs/sam-sweep/analysis-1/sweep.md`、`sweep.json`。

---

## 对 PPT 的直接影响

- 第 9 页结果表**换成全测试集的均值±标准差**（实验一），原来单样本的数字可留作案例；
- SAM 的结论要改成：“单样本召回高；全测试集上 Dice/IoU/Precision 均值最低，高召回伴随低精度”；
- 第 13 页“踩坑”不用改；
- 答辩可主动展示实验三：用一条曲线/表格证明“提示点密度 → 精度/召回权衡”。
