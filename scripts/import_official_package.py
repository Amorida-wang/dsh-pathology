"""把官方 MoNuSeg 学生数据包导入 data/，作为权威 X/Y 来源。

只做复制与索引生成，不改图像内容。sha256 以官方 XY配对清单.csv 为准，
并在复制后重新校验，确保 data/ 与分发包逐字节一致。
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import pathlib
import shutil


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="官方 MoNuSeg_学生数据包 目录")
    ap.add_argument("--data-dir", required=True, help="目标 data/ 目录")
    args = ap.parse_args()

    src = pathlib.Path(args.source)
    data = pathlib.Path(args.data_dir)
    (data / "images").mkdir(parents=True, exist_ok=True)
    (data / "masks").mkdir(parents=True, exist_ok=True)

    with (src / "XY配对清单.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    samples = []
    for row in rows:
        img_rel, mask_rel = row["X"], row["Y"]
        img_src, mask_src = src / img_rel, src / mask_rel
        if not img_src.exists() or not mask_src.exists():
            raise FileNotFoundError(f"官方包缺少文件: {img_rel} / {mask_rel}")

        img_dst = data / "images" / pathlib.Path(img_rel).name
        mask_dst = data / "masks" / pathlib.Path(mask_rel).name
        shutil.copyfile(img_src, img_dst)
        shutil.copyfile(mask_src, mask_dst)

        image_hash, mask_hash = sha256(img_dst), sha256(mask_dst)
        if image_hash.strip() != row["X_sha256"].strip():
            raise ValueError(f"图像 sha256 与官方清单不符: {img_rel}")
        if mask_hash.strip() != row["Y_sha256"].strip():
            raise ValueError(f"掩膜 sha256 与官方清单不符: {mask_rel}")

        samples.append(
            {
                "id": pathlib.Path(img_rel).stem,
                "image": f"images/{img_dst.name}",
                "mask": f"masks/{mask_dst.name}",
                "width": int(row["width"]),
                "height": int(row["height"]),
                "split": row["split"],
                "sha256": {"image": image_hash, "mask": mask_hash},
            }
        )
        print(f"imported {samples[-1]['id']}")

    manifest = {
        "schemaVersion": "1.0",
        "generatedAt": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(),
        "dataset": "MoNuSeg (RationAI), 14 对测试图，官方学生数据包",
        "samples": samples,
    }
    (data / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    golden = samples[0]["id"] if samples else ""
    (data / "samples.golden.json").write_text(
        json.dumps({"ids": [golden]}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    shutil.copyfile(src / "XY配对清单.csv", data / "XY配对清单.csv")
    for name in ("README_X与Y说明.txt", "原有数据来源与许可说明.md"):
        shutil.copyfile(src / name, data / name)
    print(f"done: {len(samples)} samples, golden={golden}")


if __name__ == "__main__":
    main()
