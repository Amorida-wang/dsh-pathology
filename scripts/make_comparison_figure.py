"""生成对比图：原图 / GT / SOTA / Our，可选第三方法（仅演示证据，非算法层工具）。"""

from __future__ import annotations

import argparse
import pathlib

import numpy as np
from PIL import Image, ImageDraw


def overlay(image: np.ndarray, mask: np.ndarray, color: tuple[int, int, int]) -> Image.Image:
    base = Image.fromarray(image).convert("RGB")
    rgba = np.zeros((*mask.shape, 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = color
    rgba[..., 3] = np.where(mask > 0, 120, 0).astype(np.uint8)
    layer = Image.fromarray(rgba, "RGBA")
    return Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--sota", required=True)
    ap.add_argument("--our", required=True)
    ap.add_argument("--third", default=None, help="可选第三方法二值掩膜（如 Cellpose）")
    ap.add_argument("--third-name", default="Third", help="第三方法显示名")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with Image.open(args.image) as im:
        image = np.asarray(im.convert("RGB"))
    paths = [args.gt, args.sota, args.our]
    if args.third:
        paths.append(args.third)
    masks = []
    for path in paths:
        with Image.open(path) as im:
            masks.append(np.asarray(im) > 0)

    panels = [
        ("Original H&E", Image.fromarray(image)),
        ("GT (union)", overlay(image, masks[0], (0, 255, 170))),
        ("StarDist SOTA", overlay(image, masks[1], (255, 60, 60))),
        ("SAM Our", overlay(image, masks[2], (70, 150, 255))),
    ]
    if args.third:
        panels.append((f"{args.third_name}", overlay(image, masks[3], (190, 90, 230))))
    size = 500
    cols = 3 if args.third else 2
    rows = 2
    canvas = Image.new("RGB", (size * cols, size * rows), "white")
    draw = ImageDraw.Draw(canvas)
    for i, (title, panel) in enumerate(panels):
        x, y = (i % cols) * size, (i // cols) * size
        canvas.paste(panel.resize((size, size)), (x, y))
        draw.rectangle((x, y, x + size, y + 22), fill=(20, 20, 20))
        draw.text((x + 8, y + 5), title, fill="white")
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
