"""Download the pretrained segmentation weights into models/ (no training).

All three backends expect local weights; the tools never download at runtime.

    python scripts/fetch_models.py              # all
    python scripts/fetch_models.py --only stardist

Targets
  stardist  models/2D_versatile_he/  (config.json + weights.h5)  ~100 MB
  sam       models/sam_vit_b_01ec64.pth                          ~375 MB
  cellpose  models/cellpose/cpsam                                ~1.2 GB
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"

TARGETS = {
    "stardist": {
        "url": "https://github.com/stardist/stardist-models/releases/download/v0.1/python_2D_versatile_he.zip",
        "archive": "2D_versatile_he.zip",
        "extract_to": "2D_versatile_he",
        "expect": "2D_versatile_he/weights_best.h5",
        "sha256": "f1696ef0631bd7e1c0e5c0d3017e2b4c6a95e284c6aab9c22fc2f08317817b28",
    },
    "sam": {
        "url": "https://dl.fbaipublicfiles.com/segment_anything/sam_vit_b_01ec64.pth",
        "file": "sam_vit_b_01ec64.pth",
        "expect": "sam_vit_b_01ec64.pth",
    },
    "cellpose": {
        "url": "https://huggingface.co/mouseland/cellpose-sam/resolve/main/cpsam",
        "file": "cellpose/cpsam",
        "expect": "cellpose/cpsam",
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, target: Path, attempts: int = 6) -> None:
    """Download with resume support; large hosts drop connections mid-transfer."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(1, attempts + 1):
        existing = partial.stat().st_size if partial.exists() else 0
        headers = {"User-Agent": "dsh-pathology"}
        if existing:
            headers["Range"] = f"bytes={existing}-"
        request = Request(url, headers=headers)
        try:
            with urlopen(request, timeout=120) as response:
                resuming = existing > 0 and response.status == 206
                total = int(response.headers.get("Content-Length") or 0) + (existing if resuming else 0)
                mode = "ab" if resuming else "wb"
                done = existing if resuming else 0
                next_report = 0.1
                with partial.open(mode) as handle:
                    while True:
                        chunk = response.read(1 << 20)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        if total and done / total >= next_report:
                            print(f"  {target.name}: {done / total:.0%}", flush=True)
                            next_report += 0.1
            if total and done < total:
                raise RuntimeError(f"incomplete transfer {done}/{total} bytes")
            partial.replace(target)
            return
        except Exception as error:  # noqa: BLE001 - retry on any transport failure
            print(f"  {target.name}: attempt {attempt} failed ({error}); resuming", flush=True)
            time.sleep(2)
    raise RuntimeError(f"download failed after {attempts} attempts: {url}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="comma separated: stardist,sam,cellpose")
    parser.add_argument("--attempts", type=int, default=6)
    args = parser.parse_args()
    wanted = [k.strip() for k in args.only.split(",")] if args.only else list(TARGETS)

    for name in wanted:
        spec = TARGETS.get(name)
        if not spec:
            print(f"unknown target: {name}", file=sys.stderr)
            return 2
        expected = MODELS / spec["expect"]
        if expected.is_file():
            print(f"{name}: already present ({expected.relative_to(ROOT)})")
            continue

        print(f"{name}: downloading {spec['url']}", flush=True)
        if spec.get("archive"):
            archive = MODELS / spec["archive"]
            download(spec["url"], archive, attempts=args.attempts)
            if spec.get("sha256") and sha256(archive) != spec["sha256"]:
                print(f"{name}: sha256 mismatch, refusing to extract", file=sys.stderr)
                return 3
            print(f"{name}: extracting", flush=True)
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(MODELS)
            archive.unlink(missing_ok=True)
        else:
            download(spec["url"], MODELS / spec["file"], attempts=args.attempts)

        if not expected.is_file():
            print(f"{name}: expected file missing after install: {expected}", file=sys.stderr)
            return 3
        print(f"{name}: ok")

    print("done ->", MODELS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
