# agent —— Agent 编排层

这一层负责“把任务交给模型、让模型按顺序调用 `pathology_tools/` 里的脚本、
把每次调用的参数和产物落到 `runs/`”。它不实现算法。

## 跑一次

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
python agent/run_agent.py                      # 用 agent/prompts/task.md
python agent/run_agent.py "对 golden 样本做质控" --session-id demo-001
python agent/run_agent.py --task-file my_task.md --session-id demo-002
python agent/run_agent.py --dry-run            # 只生成提示词，不调模型
```

`--dry-run` 会把拼好的提示词写到 `runs/<sessionId>/prompt.md`，队友不花 token 也能看任务长什么样。

## 运行时约定

| 项 | 值 |
|---|---|
| profile | `sdk-minimal`（只有 pwsh、read_image、working_directory） |
| 模型 | `deepseek-flash`（`DSH_MODEL` 可覆盖） |
| harness home | `<repo>/.dsh-home`（`DSH_HOME` 可覆盖） |
| 工作目录 | 仓库根目录 |
| 会话产物 | `runs/<sessionId>/session.json` + 各工具的 `result.json` |

`run_agent.py` 会把 `HOME`/`XDG_CACHE_HOME` 重定向到 `<repo>/.home`：打包运行时要往
`~/.cache/pkg` 解压原生模块，该路径在本机不可写，重定向后整个运行自包含。

## 跑完之后收证据

```powershell
python scripts/collect_evidence.py --session demo-001 `
  --log .dsh-home/sessions/*/demo-001/session.v3.jsonl
```

产出 `runs/<session>/evidence-summary.{json,md}` 与 `session-trace.md`。

## 两条路线

**路线 A（当前默认）**：agent 用 `pwsh` 直接调脚本，零依赖。
模型自己决定先跑 segment 还是先跑 qc，这就是 PPT 里的“工具选择与顺序”。

**路线 B（第二阶段）**：把脚本包装成 DSH 工具插件，让模型看到结构化 schema。
见 `profile/cordis.patch.yml` 里的注释示例。

## 一次任务的两个 analysis

- `analysis-1`：分割 → 测量 → 质控 → 评价；
- `analysis-2`：复用 `analysis-1` 的产物，补充报告与结论。

这条“复用上游产物”的链路正是老师那页 PPT 里 Analysis① → Analysis② 的落点。
