<!-- 由 scripts/make_fixtures.py 生成，请勿手工修改；修改请改脚本内 README 文本。 -->

# 前端联调 fixtures

后端未就绪时用本目录的静态数据先跑通渲染，字段与 `docs/api-contract.md` 一致；
后端就绪后把 fetch 地址换成 `/api/…` 即可，无需改字段。

| 文件 | 对应接口 / 用途 |
|---|---|
| `samples.json` | `GET /api/samples` 的响应体 |
| `session.json` | `GET /api/sessions/{sessionId}` 的响应体 |
| `events.jsonl` | SSE 事件序列，每行 `{event, data}` |
| `events.sse` | 同序列的 SSE 原文，可直接喂给 EventSource mock |
| `report.md` | `tool/result` 中 `kind=report` 的 artifact 文件 |
| `comparison.png` | `kind=comparison` 的 artifact 文件 |
| `artifacts_index.json` | artifact URL → 本地 fixture 文件映射 |

报告取法（不要改成 reportMarkdown 或 assistant/text）：

```js
const a = evt.artifacts.find(x => x.kind === 'report');
const url = `/api/artifacts/${sessionId}/${analysisId}/report/${a.path}`;
const markdown = await (await fetch(url)).text();
```

重新生成：`python scripts/make_fixtures.py`。
