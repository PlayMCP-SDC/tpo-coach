"""생성된 제품샷을 서빙 DB 에 반영 — clothing_items.image_url 갱신.

새 컬럼을 만들지 않는다(스키마 단일 출처 유지). scripts/build_serving_db.py
(outfits 담당) 뒤에 실행해 같은 파일의 clothing_items 만 손본다.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

from playmcp_server.db.build_item_manifest import COLOR16_EN, item_key

logger = logging.getLogger("playmcp_server.db.apply_item_images")

# 서빙 URL 확장자 단일 출처. 업로드는 WebP 변환(scripts/upload_item_images.py)
# 이라 URL 은 .webp 이지만, 로컬 마스터는 생성된 .png 를 존재 확인한다.
_EXT = ".webp"


def apply(conn: sqlite3.Connection, images_dir: Path, url_base: str) -> int:
    """이미지가 존재하는 조합의 clothing_items.image_url 을 공개 URL 로 UPDATE."""
    images_dir = Path(images_dir)
    base = url_base.rstrip("/")
    rows = conn.execute(
        "SELECT id, category, subcategory, color, length FROM clothing_items "
        "WHERE color IS NOT NULL AND subcategory IS NOT NULL "
        "AND deleted_at IS NULL"
    ).fetchall()
    updated = 0
    for oid, cat, sub, color, length in rows:
        if color not in COLOR16_EN:
            continue
        key = item_key(cat, sub, color, length)
        if (images_dir / "items" / f"{key}.png").exists():
            conn.execute(
                "UPDATE clothing_items SET image_url = ? WHERE id = ?",
                (f"{base}/items/{key}{_EXT}", oid),
            )
            updated += 1
    conn.commit()
    return updated


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="서빙 DB 에 제품샷 URL 반영")
    ap.add_argument(
        "--db", required=True, help="서빙 clothing.db (build_serving_db 산출물)"
    )
    ap.add_argument("--images-dir", required=True)
    ap.add_argument(
        "--url-base", default="https://pub-15ec30a1728645b1ae95276a40c698d4.r2.dev"
    )
    args = ap.parse_args()
    conn = sqlite3.connect(args.db)
    try:
        n = apply(conn, Path(args.images_dir), args.url_base)
    finally:
        conn.close()
    logger.info("clothing_items.image_url %d행 갱신", n)


if __name__ == "__main__":
    main()
