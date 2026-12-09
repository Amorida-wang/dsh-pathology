"""细胞核实例分割：--params method=stardist（SOTA）| sam（Our）。"""

from __future__ import annotations

import numpy as np

try:
    from . import common
except ImportError:  # 直接 python pathology_tools/segment.py 运行
    import common


def handler(run: common.ToolRun, args) -> None:
    method = str(run.params.get("method", "stardist"))
    image_path = common.resolve_input(args.input)
    image = common.read_rgb(image_path)
    run.log(f"输入 {image.shape[1]}x{image.shape[0]} 图像，后端={method}")

    backend = common.get_backend(method)
    output = backend(image, run.params)
    labels = np.asarray(output["labels"], dtype=np.uint16)
    if labels.max() == 0:
        raise RuntimeError("分割结果为空，未检测到任何细胞核")

    instance_path = run.artifacts_dir / "instances.png"
    binary_path = run.artifacts_dir / "binary.png"
    common.write_instances(instance_path, labels)
    common.write_binary(binary_path, labels > 0)
    run.add_artifact("instanceMask", "instances.png", source=instance_path)
    run.add_artifact("binaryMask", "binary.png", source=binary_path)

    run.metrics["nucleiCount"] = int(labels.max())
    run.metrics["foregroundRatio"] = round(float((labels > 0).mean()), 6)
    run.metrics["method"] = method
    meta = output.get("meta", {})
    if "promptCount" in meta:
        run.metrics["promptCount"] = int(meta["promptCount"])
    run.params["resolvedMethod"] = meta
    if meta.get("variant"):
        run.warn(f"Our 方法说明: {meta['variant']}（SAM 需要提示，非纯自动分割）")


def main() -> None:
    try:
        from . import common as c
    except ImportError:
        import common as c
    c.execute("segment", handler)


if __name__ == "__main__":
    main()
