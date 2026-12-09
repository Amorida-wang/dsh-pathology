# 工具契约 v1.0

所有算法脚本必须遵守本文件，否则 agent 与后端无法稳定调用。

## 命令行

```bash
python pathology_tools/<tool>.py \
  --input <图像路径> \
  --out-dir <输出目录> \
  [--mask <GT 路径>] \
  [--params key=value ...]
```

规则：

- 必填：`--input`、`--out-dir`；`evaluate.py` 额外要求 `--mask`；
- `--params` 可重复，值按 YAML 标量解析（`0.5` → float，`true` → bool，其余为 str）；
- 只允许写 `--out-dir` 内部；禁止写 `data/`、禁止写别的工具目录；
- 禁止联网。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功，`result.json` 已写且 `ok: true` |
| 2 | 参数错误 |
| 3 | 运行时错误（文件损坏、模型失败等） |

失败时也要写 `result.json`（`ok: false` + `error` 字段），方便后端展示。

## result.json

```json
{
  "schemaVersion": "1.0",
  "ok": true,
  "tool": "segment",
  "startedAt": "2026-12-07T16:00:00+08:00",
  "finishedAt": "2026-12-07T16:00:03+08:00",
  "durationMs": 3120,
  "params": { "threshold": 0.5 },
  "input": { "image": "data/images/….png", "mask": null },
  "artifacts": [
    { "kind": "mask", "path": "artifacts/mask.png", "sha256": "…" }
  ],
  "metrics": { "nucleiCount": 571, "foregroundRatio": 0.183 },
  "warnings": [],
  "error": null
}
```

规则：

- `artifacts[].path` 相对 `--out-dir`，且必须以 `artifacts/` 开头（见 `result.schema.json` 的 `pattern`）；
- `metrics` 字段按工具固定，见下表，不准改名；
- 机器可校验版本见 `docs/schemas/result.schema.json`。

## 各工具的 metrics

| 工具 | 必填 metrics | 必填 artifacts |
|---|---|---|
| `segment.py` | `nucleiCount: int`、`foregroundRatio: float` | `kind: "instanceMask"`（16 位实例标签 PNG）、`kind: "binaryMask"` |
| `measure.py` | `objectCount: int`、`areaMean: float`、`areaP50: float` | `kind: "objectsCsv"` |
| `qc.py` | `passed: bool`、`checks: [{name, passed, detail}]` | `kind: "qcJson"` |
| `evaluate.py` | `dice: float`、`iou: float`、`precision: float`、`recall: float` | `kind: "evalJson"` |
| `report.py` | `sections: int` | `kind: "report"`（Markdown） |

## 日志

- `stdout` 只放人类可读进度，一行一件事；
- `stderr` 放错误详情；
- 不要打印超长 JSON；结构化结果一律进 `result.json`。

## 最小骨架

```python
import argparse, json, pathlib, datetime

def parse_params(pairs):
    out = {}
    for item in pairs or []:
        k, _, v = item.partition("=")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--mask")
    ap.add_argument("--params", action="append")
    args = ap.parse_args()
    out = pathlib.Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)
    result = {"schemaVersion": "1.0", "ok": True, "tool": "segment",
              "params": parse_params(args.params), "artifacts": [],
              "metrics": {}, "warnings": [], "error": None}
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                     encoding="utf-8")

if __name__ == "__main__":
    main()
```