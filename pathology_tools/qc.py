"""质控：对实例掩膜做可解释的规则检查。"""

from __future__ import annotations

import json

try:
    from . import common
except ImportError:
    import common


def handler(run: common.ToolRun, args) -> None:
    labels = common.read_instances(common.resolve_input(args.input))
    n = int(labels.max())
    foreground = float((labels > 0).mean())
    areas = []
    if n:
        import numpy as np

        areas = np.bincount(labels.ravel())[1:].astype(float)
    max_area = float(areas.max()) if len(areas) else 0.0
    min_n = int(run.params.get("minNuclei", 50))
    max_n = int(run.params.get("maxNuclei", 3000))
    fg_min = float(run.params.get("foregroundMin", 0.02))
    fg_max = float(run.params.get("foregroundMax", 0.60))
    area_cap = float(run.params.get("maxAreaPx", 3000))

    checks = [
        {
            "name": "nonEmpty",
            "passed": n > 0,
            "detail": f"nucleiCount={n}",
        },
        {
            "name": "countInRange",
            "passed": min_n <= n <= max_n,
            "detail": f"{n} not in [{min_n}, {max_n}]",
        },
        {
            "name": "foregroundRatioInRange",
            "passed": fg_min <= foreground <= fg_max,
            "detail": f"foregroundRatio={foreground:.4f}, expected [{fg_min}, {fg_max}]",
        },
        {
            "name": "noOversizedObject",
            "passed": max_area <= area_cap,
            "detail": f"maxAreaPx={max_area:.0f}, cap={area_cap:.0f}",
        },
    ]
    passed = all(item["passed"] for item in checks)
    payload = {"passed": passed, "checks": checks, "nucleiCount": n}
    run.add_artifact("qcJson", "qc.json", content=json.dumps(payload, ensure_ascii=False, indent=2))
    run.metrics["passed"] = bool(passed)
    run.metrics["checks"] = checks
    run.metrics["checksPassed"] = int(sum(item["passed"] for item in checks))
    if not passed:
        run.warn("质控未通过，请检查 " + ", ".join(c["name"] for c in checks if not c["passed"]))


def main() -> None:
    try:
        from . import common as c
    except ImportError:
        import common as c
    c.execute("qc", handler)


if __name__ == "__main__":
    main()
