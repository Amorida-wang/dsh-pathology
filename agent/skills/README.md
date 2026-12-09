# agent/skills

两个写作类 Skill，供 agent 在生成报告时参考。格式是 DSH 的 `SKILL.md`
约定（YAML frontmatter + 正文），当前通过任务书引用，而不是由 harness 自动挂载。

## scientific-writing.md

纯方法指导，可直接使用。核心约束与本项目一致：

- 不编造证据、不隐藏不确定性；
- 指标必须来自 `runs/` 里的 `result.json`；
- 必须写明 GT 是二值并集、不能给实例级 AJI/PQ。

注意：原文引用的 `references/*.md` 没有随附，遇到引用处按原则处理即可。

## report.md

原始的渲染流程依赖 `~/.claude/skills/report/render.mjs`（未随附），
本项目用现成的替代：

```bash
python scripts/make_visual_report.py --run-dir runs/<session>/<analysis>
```

它把 `result.json` / `report.md` / `comparison.png` 渲染成一个自包含的 HTML
（不依赖 CDN），效果与 skill 描述的「设计过的报告页」一致。

写报告时的顺序建议：

1. 先按 `scientific-writing.md` 的要求组织证据与措辞；
2. 用 `report.py` 产出 Markdown；
3. 再用 `make_visual_report.py` 生成 HTML 版本给演示用。

## git-workflow.md

团队协作规范：分支模型、提交信息、同步与合并、冲突裁决、文件归属边界、
本仓库特有的坑（代理证书、push rejected、数据不入库、cp932）。

给队友 agent 的用法，直接说一句：

> 先读 `agent/skills/git-workflow.md`，按里面的分支与合并流程操作；改动只碰你负责的目录。