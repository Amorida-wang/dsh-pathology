# 契约总览

本仓库的跨层接口由四份文件定义。**它们比代码更权威**：代码与契约冲突时，以契约为准，
或者先改契约再改代码。

## 文件

| 文件 | 负责 | 约束对象 |
|---|---|---|
| `data-contract.md` | 数据 | `data/manifest.json`、`runs/` 目录、证据文件 |
| `tool-contract.md` | 算法 | `pathology_tools/*.py` 的命令行与 `result.json` |
| `api-contract.md` | 前端 | `backend/` 的 REST / SSE 接口 |
| `schemas/*.json` | 共享 | 机器可校验的 JSON Schema，与上面三份一一对应 |

## 依赖方向

```
manifest.json  ──►  pathology_tools  ──►  runs/<session>/.../result.json  ──►  backend  ──►  frontend
   (数据契约)         (工具契约)              (证据契约，属数据契约)              (API 契约)
```

任何一层都不能跳过上一层直接读对方的内部实现：

- 算法只读 `data/manifest.json`，不扫描目录猜文件；
- 前端只读 `result.json` 与 `runs/`，不 import `pathology_tools`；
- 数据层不写算法逻辑，只做校验、索引与证据落盘。

## 变更流程

1. 提 issue 或在群里说明要改哪个字段、为什么；
2. **先改** `schemas/*.schema.json` 和对应的 `.md`；
3. 再改实现；
4. 更新 `tests/check_integration.py` 与 `tests/test_contracts.py` 的断言；
5. 提交信息里写 `contract: docs/xxx.md`。

契约变更必须通知另外两人，因为它会同时影响三份代码。

## 版本

`manifest.schema.json` 与 `result.schema.json` 顶层都有 `schemaVersion`，当前为 `"1.0"`。
新增可选字段不升版本；删除字段或改语义必须升到 `"2.0"` 并同步改所有实现。

## 归属

| 契约 | 归属 |
|---|---|
| `data-contract.md` + `manifest.schema.json` | 数据 |
| `tool-contract.md` + `result.schema.json` | 算法 |
| `api-contract.md` | 前端 |
| `contracts.md`（本文件） | 数据 |