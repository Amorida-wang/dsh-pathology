"""算法层公共基础：契约 CLI、result.json 写入、manifest 读取、后端注册表。

本层只依赖 data/manifest.json 与 --input / --mask 传入的路径；不扫描 data/，
不写 data/，不联网。所有工具通过 execute() 进入，保证失败也写 result.json。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import sys
import traceback
from typing import Any, Callable

import numpy as np
from PIL import Image

SCHEMA_VERSION = "1.0"
PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
MANIFEST_PATH = DATA_DIR / "manifest.json"
MODELS_DIR = PROJECT_ROOT / "models"
SCHEMAS_DIR = PROJECT_ROOT / "docs" / "schemas"

REQUIRED_METRICS: dict[str, tuple[str, ...]] = {
    "segment": ("nucleiCount", "foregroundRatio"),
    "measure": ("objectCount", "areaMean", "areaP50"),
    "qc": ("passed", "checks"),
    "evaluate": ("dice", "iou", "precision", "recall"),
    "report": ("sections",),
}
REQUIRED_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "segment": ("instanceMask", "binaryMask"),
    "measure": ("objectsCsv",),
    "qc": ("qcJson",),
    "evaluate": ("evalJson",),
    "report": ("report",),
}


class ParamError(ValueError):
    """参数错误，退出码 2。"""


# --------------------------------------------------------------------------- #
# 通用小工具
# --------------------------------------------------------------------------- #
def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def parse_params(pairs: list[str] | None) -> dict[str, Any]:
    """按契约解析 --params key=value：YAML/JSON 标量，其余为字符串。"""
    out: dict[str, Any] = {}
    for item in pairs or []:
        key, sep, value = item.partition("=")
        if not sep or not key:
            raise ParamError(f"--params 格式应为 key=value，收到: {item!r}")
        try:
            out[key] = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            out[key] = value
    return out


def display_path(path: str | os.PathLike[str]) -> str:
    """result.json 里记录路径：项目内用相对路径，项目外保留绝对路径。"""
    p = pathlib.Path(path).resolve()
    try:
        return p.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return p.as_posix()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    p = pathlib.Path(path) if path else MANIFEST_PATH
    if not p.exists():
        raise ParamError(f"找不到 manifest.json: {p}（算法层只读 manifest，不扫描目录）")
    with p.open(encoding="utf-8") as f:
        manifest = json.load(f)
    if manifest.get("schemaVersion") != SCHEMA_VERSION:
        raise ParamError(f"manifest schemaVersion 不匹配: {manifest.get('schemaVersion')}")
    return manifest


def find_sample(sample_id: str, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest or load_manifest()
    for sample in manifest["samples"]:
        if sample["id"] == sample_id:
            return sample
    raise ParamError(f"manifest 中没有样本 id: {sample_id}")


def resolve_input(value: str, manifest: dict[str, Any] | None = None) -> pathlib.Path:
    """--input 可以是路径，也可以是 manifest 中的样本 id。"""
    p = pathlib.Path(value)
    if p.exists():
        return p.resolve()
    if "/" not in value and "\\" not in value:
        sample = find_sample(value, manifest)
        resolved = (DATA_DIR / sample["image"]).resolve()
        if resolved.exists():
            return resolved
    raise ParamError(f"--input 不是存在的文件，也不是 manifest 样本 id: {value}")


def read_rgb(path: str | os.PathLike[str]) -> np.ndarray:
    p = pathlib.Path(path)
    if not p.exists():
        raise ParamError(f"图像不存在: {p}")
    try:
        with Image.open(p) as im:
            return np.asarray(im.convert("RGB"), dtype=np.uint8)
    except Exception as exc:  # noqa: BLE001 - 图像损坏属运行时错误
        raise RuntimeError(f"无法读取图像 {p}: {exc}") from exc


def read_binary(path: str | os.PathLike[str]) -> np.ndarray:
    p = pathlib.Path(path)
    if not p.exists():
        raise ParamError(f"掩膜不存在: {p}")
    try:
        with Image.open(p) as im:
            arr = np.asarray(im.convert("L"))
        return (arr > 127).astype(np.uint8)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"无法读取掩膜 {p}: {exc}") from exc


def read_instances(path: str | os.PathLike[str]) -> np.ndarray:
    """读取 16 位实例标签 PNG；Mode 'I;16' 按小端保存。"""
    p = pathlib.Path(path)
    if not p.exists():
        raise ParamError(f"实例掩膜不存在: {p}")
    try:
        with Image.open(p) as im:
            arr = np.asarray(im)
        if arr.dtype == np.uint8:
            # 二值 0/255 掩膜视为单个连通对象，避免 max() 返回 255
            values = np.unique(arr)
            if set(values.tolist()).issubset({0, 255}):
                return (arr > 0).astype(np.uint16)
        return arr.astype(np.uint16)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"无法读取实例掩膜 {p}: {exc}") from exc


def write_instances(path: pathlib.Path, labels: np.ndarray) -> None:
    labels = np.asarray(labels, dtype=np.uint16)
    Image.fromarray(labels.astype("<u2"), mode="I;16").save(path)


def write_binary(path: pathlib.Path, binary: np.ndarray) -> None:
    Image.fromarray((np.asarray(binary) > 0).astype(np.uint8) * 255, mode="L").save(path)


def binary_metrics(pred: np.ndarray, gt: np.ndarray) -> dict[str, float | int]:
    """二值前景 Dice / IoU / Precision / Recall（GT 是实例并集，不能算 AJI/PQ）。"""
    p = np.asarray(pred) > 0
    g = np.asarray(gt) > 0
    if p.shape != g.shape:
        raise ParamError(f"预测与参考尺寸不一致: {p.shape} vs {g.shape}")
    tp = int(np.logical_and(p, g).sum())
    fp = int(np.logical_and(p, ~g).sum())
    fn = int(np.logical_and(~p, g).sum())
    dice = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 1.0
    iou = tp / (tp + fp + fn) if (tp + fp + fn) else 1.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    return {
        "dice": round(float(dice), 6),
        "iou": round(float(iou), 6),
        "precision": round(float(precision), 6),
        "recall": round(float(recall), 6),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


# --------------------------------------------------------------------------- #
# 后端注册表：新增方法只需 register，不改工具 CLI
# --------------------------------------------------------------------------- #
_BACKENDS: dict[str, Callable[..., Any]] = {}


def register_backend(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        if name in _BACKENDS:
            raise RuntimeError(f"重复注册后端: {name}")
        _BACKENDS[name] = fn
        return fn

    return deco


def get_backend(name: str) -> Callable[..., Any]:
    if name not in _BACKENDS:
        # 导入即触发 @register_backend 注册
        __import__(f"backend_{name}")
    if name not in _BACKENDS:
        raise ParamError(f"未知分割后端: {name}；可用: {list_backends()}")
    return _BACKENDS[name]


def list_backends() -> list[str]:
    return sorted(_BACKENDS)


# --------------------------------------------------------------------------- #
# 每次工具调用的运行上下文
# --------------------------------------------------------------------------- #
class ToolRun:
    def __init__(
        self,
        tool: str,
        out_dir: pathlib.Path,
        params: dict[str, Any],
        image: str | None = None,
        mask: str | None = None,
    ) -> None:
        self.tool = tool
        self.out_dir = pathlib.Path(out_dir).resolve()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir = self.out_dir / "artifacts"
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.started = now_iso()
        self._start = dt.datetime.now()
        self.params = params
        self.metrics: dict[str, Any] = {}
        self.warnings: list[str] = []
        self.artifacts: list[dict[str, str]] = []
        self.input = {
            "image": display_path(image) if image else None,
            "mask": display_path(mask) if mask else None,
        }
        (self.out_dir / "params.json").write_text(
            json.dumps(params, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def log(self, message: str) -> None:
        print(f"[{self.tool}] {message}", flush=True)

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"[{self.tool}] WARN: {message}", file=sys.stderr, flush=True)

    def add_artifact(
        self,
        kind: str,
        filename: str,
        *,
        content: bytes | str | None = None,
        source: pathlib.Path | None = None,
    ) -> dict[str, str]:
        """登记产物；content 或 source 二选一。path 相对 --out-dir。"""
        base = self.artifacts_dir.resolve()
        dest = (base / filename).resolve()
        if not dest.is_relative_to(base):
            raise ParamError(f"artifact 文件名越界: {filename}")
        if content is not None:
            if isinstance(content, str):
                content = content.encode("utf-8")
            dest.write_bytes(content)
        elif source is not None:
            src = pathlib.Path(source).resolve()
            if src != dest:
                dest.write_bytes(src.read_bytes())
        if not dest.exists():
            raise ParamError(f"artifact 未落盘: {dest}")
        item = {
            "kind": kind,
            "path": f"artifacts/{dest.name}",
            "sha256": sha256_file(dest),
        }
        self.artifacts.append(item)
        return item

    def validate_contract(self) -> None:
        missing_metrics = [k for k in REQUIRED_METRICS[self.tool] if k not in self.metrics]
        kinds = {a["kind"] for a in self.artifacts}
        missing_artifacts = [k for k in REQUIRED_ARTIFACTS[self.tool] if k not in kinds]
        if missing_metrics or missing_artifacts:
            raise RuntimeError(
                f"契约校验失败：缺 metrics={missing_metrics}, 缺 artifacts={missing_artifacts}"
            )

    def result(self, ok: bool, error: dict[str, str] | None = None) -> dict[str, Any]:
        finished = now_iso()
        return {
            "schemaVersion": SCHEMA_VERSION,
            "ok": ok,
            "tool": self.tool,
            "startedAt": self.started,
            "finishedAt": finished,
            "durationMs": int((dt.datetime.now() - self._start).total_seconds() * 1000),
            "params": self.params,
            "input": self.input,
            "artifacts": self.artifacts,
            "metrics": self.metrics,
            "warnings": self.warnings,
            "error": error,
        }

    def write(self, ok: bool, error: dict[str, str] | None = None) -> None:
        payload = self.result(ok, error)
        schema_path = SCHEMAS_DIR / "result.schema.json"
        if schema_path.exists():
            try:
                import jsonschema

                jsonschema.validate(payload, json.loads(schema_path.read_text(encoding="utf-8")))
            except ImportError:
                pass
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"result.json 未通过 schema 校验: {exc}") from exc
        (self.out_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def base_parser(tool: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=f"python pathology_tools/{tool}.py",
        description=f"dsh-pathology 算法层工具: {tool}",
    )
    ap.add_argument("--input", required=True, help="图像/掩膜路径，或 manifest 中的样本 id")
    ap.add_argument("--out-dir", required=True, help="仅允许写入该目录")
    ap.add_argument("--mask", help="evaluate.py 必填；其它工具可选")
    ap.add_argument("--params", action="append", default=[], metavar="key=value")
    return ap


def execute(tool: str, handler: Callable[[ToolRun, argparse.Namespace], None]) -> None:
    """统一入口：解析参数 → 调用 handler → 写 result.json → 按契约退出。"""
    args = base_parser(tool).parse_args()
    try:
        params = parse_params(args.params)
        if tool == "evaluate" and not args.mask:
            raise ParamError("evaluate.py 必须提供 --mask")
        run = ToolRun(tool, pathlib.Path(args.out_dir), params, args.input, args.mask)
    except ParamError as exc:
        print(f"参数错误: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(2) from exc

    code = 0
    try:
        handler(run, args)
        run.validate_contract()
        run.write(ok=True)
        run.log(f"完成，结果写入 {run.out_dir / 'result.json'}")
    except ParamError as exc:
        code = 2
        print(f"参数错误: {exc}", file=sys.stderr, flush=True)
        run.write(ok=False, error={"code": "PARAM_ERROR", "message": str(exc)})
    except Exception as exc:  # noqa: BLE001
        code = 3
        traceback.print_exc(file=sys.stderr)
        try:
            run.write(
                ok=False,
                error={"code": "RUNTIME_ERROR", "message": f"{type(exc).__name__}: {exc}"},
            )
        except Exception as write_exc:  # noqa: BLE001
            print(f"写 result.json 失败: {write_exc}", file=sys.stderr)
    raise SystemExit(code)
