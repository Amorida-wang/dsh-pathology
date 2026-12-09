# API 契约 v1.0

后端：FastAPI，默认 `http://127.0.0.1:8000`。所有 JSON 字段用 **camelCase**。

## 通用

- 成功：HTTP 2xx + JSON
- 失败：HTTP 4xx/5xx + `{ "code": "SAMPLE_NOT_FOUND", "message": "…" }`
- 时间一律 ISO 8601 带时区

## 接口

### POST /api/task

提交一句自然语言任务。

```json
// 请求
{ "prompt": "对 golden 样本做分割、测量、质控并出报告", "sessionId": null }

// 202
{ "sessionId": "calculator-…-001", "status": "queued" }
```

`sessionId` 为空时由后端生成（UUID 或时间戳）。

### GET /api/sessions/{sessionId}

```json
{
  "sessionId": "…",
  "status": "running",            // queued | running | completed | failed
  "prompt": "…",
  "analyses": [
    { "id": "analysis-1", "status": "completed", "tools": ["segment", "measure"] }
  ]
}
```

### GET /api/sessions/{sessionId}/events

Server-Sent Events，`text/event-stream`。每个事件：

```
event: tool/call
data: {"sessionId":"…","analysisId":"analysis-1","tool":"segment","args":{"input":"…"}}
```

事件类型固定为：

| event | data 关键字段 |
|---|---|
| `analysis/start` | `sessionId`, `analysisId` |
| `tool/call` | `sessionId`, `analysisId`, `tool`, `args` |
| `tool/result` | `sessionId`, `analysisId`, `tool`, `ok`, `metrics`, `durationMs`, `artifacts` |
| `assistant/text` | `sessionId`, `text` |
| `session/end` | `sessionId`, `status` |

浏览器端用 `EventSource` 订阅；连接关闭即结束。

### 报告（Markdown）怎么取

报告是**文件**，不走事件流。`report.py` 把 Markdown 写到
`runs/<sessionId>/<analysisId>/report/artifacts/report.md`，并在自己的
`result.json` 里登记：

```json
"artifacts": [{ "kind": "report", "path": "artifacts/report.md" }]
```

前端在 `tool/result` 事件的 `artifacts` 里找到 `kind == "report"` 的项，
拼出下面的 URL 拉原文，再用客户端 Markdown 渲染：

```
GET /api/artifacts/{sessionId}/{analysisId}/report/artifacts/report.md
```

不要这样做：

- 不要要求 `tool/result` 里再带一份 `reportMarkdown` 字段——`result.json` 的
  schema 是 `additionalProperties: false`，加字段会直接违反契约，而且内容会与
  文件副本产生漂移；
- 不要把 `assistant/text` 当作报告正文——它是模型的口头总结，措辞每次都可能不同，
  不是可复现的产物，只适合显示在对话气泡里。


### GET /api/samples

返回 `manifest.json` 的 `samples`（只读投影，字段不变）。

### GET /api/samples/{id}/image

返回原图 PNG。查询参数 `overlay=mask` 时返回叠加了 GT 的预览图。

### GET /api/artifacts/{sessionId}/{analysisId}/{toolName}/{path}

返回 `runs/` 下的产物；`path` 只允许 `artifacts/` 内相对路径，禁止 `..`。

## 前端展示要求

1. 任务输入框 + 提交按钮；
2. 样本选择（来自 `/api/samples`）+ 原图/GT 切换；
3. 图像支持缩放与平移（滚轮 + 拖拽），掩膜半透明叠加，可开关；
4. 工具调用进度（订阅 SSE，显示 tool name 与耗时）；
5. 指标表：Dice / IoU / 细胞核数 / 前景占比；
6. 报告区：按上面「报告怎么取」的方式，从 `/api/artifacts/…` 拉 `report.md` 并渲染。

## 联调方式

后端未就绪时，前端可用 `docs/fixtures/` 里的静态 JSON 先跑通渲染；
后端就绪后把 fetch 地址换成 `/api/…` 即可，字段不变。