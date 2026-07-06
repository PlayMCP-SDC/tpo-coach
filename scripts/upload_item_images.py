"""생성 제품샷을 R2 에 업로드 — items/<key>.webp (기본 WebP 변환).

upload_images.py 의 boto3 R2 클라이언트 패턴 재사용. 키 규약은
build_item_manifest.item_key 단일 출처.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

from PIL import Image


def to_webp(png_bytes: bytes, quality: int = 82) -> bytes:
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    out = io.BytesIO()
    img.save(out, "WEBP", quality=quality, method=6)
    return out.getvalue()


def _client():
    import boto3
    from dotenv import load_dotenv

    load_dotenv(str(Path(__file__).resolve().parent.parent / ".env"))
    return boto3.client(
        "s3",
        endpoint_url=os.environ["R2_ENDPOINT_URL"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
    ), os.environ.get("R2_BUCKET", "tpo-clothing")


def main() -> None:
    ap = argparse.ArgumentParser(description="제품샷 → R2 업로드(WebP)")
    ap.add_argument("--images-dir", required=True)
    ap.add_argument("--quality", type=int, default=82)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    pngs = sorted((Path(args.images_dir) / "items").glob("*.png"))
    print(f"업로드 대상 {len(pngs)}장", file=sys.stderr)
    if args.dry_run:
        for p in pngs:
            print(f"[dry-run] items/{p.stem}.webp", file=sys.stderr)
        return
    s3, bucket = _client()
    for p in pngs:
        body = to_webp(p.read_bytes(), args.quality)
        s3.put_object(
            Bucket=bucket, Key=f"items/{p.stem}.webp", Body=body,
            ContentType="image/webp",
        )
    print(f"완료 {len(pngs)}장 → {bucket}/items/", file=sys.stderr)


if __name__ == "__main__":
    main()
