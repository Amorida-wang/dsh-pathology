"""实例测量：读取 16 位 instanceMask，输出逐核面积与统计量。"""

from __future__ import annotations

import csv

import numpy as np
from skimage import measure as skmeasure

try:
    from . import common
except ImportError:
    import common


def handler(run: common.ToolRun, args) -> None:
    path = common.resolve_input(args.input)
    labels = common.read_instances(path)
    regions = skmeasure.regionprops(labels)
    if not regions:
        raise RuntimeError("实例掩膜中没有对象")

    csv_path = run.artifacts_dir / "objects.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "area_px", "centroid_y", "centroid_x", "eccentricity"])
        for region in regions:
            writer.writerow(
                [
                    region.label,
                    int(region.area),
                    round(float(region.centroid[0]), 2),
                    round(float(region.centroid[1]), 2),
                    round(float(region.eccentricity), 4),
                ]
            )
    run.add_artifact("objectsCsv", "objects.csv", source=csv_path)

    areas = np.asarray([r.area for r in regions], dtype=np.float64)
    run.metrics["objectCount"] = int(len(regions))
    run.metrics["areaMean"] = round(float(areas.mean()), 3)
    run.metrics["areaP50"] = round(float(np.percentile(areas, 50)), 3)
    run.metrics["areaMin"] = round(float(areas.min()), 3)
    run.metrics["areaMax"] = round(float(areas.max()), 3)


def main() -> None:
    try:
        from . import common as c
    except ImportError:
        import common as c
    c.execute("measure", handler)


if __name__ == "__main__":
    main()
