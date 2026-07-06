"""AI 생성 하의(bottom) 제품샷 → 독립 SQLite 카탈로그(bottom_items) 빌더.

기존 K-Fashion `clothing.db`/`clothing_items` 를 재사용하지 않는다. 파일명이
카탈로그의 단일 출처다: `bottom_{subcategory}_{color_slug}_{length_slug}.png`
예) bottom_pants_black_long.png / bottom_skirt_skyblue_short.png

CLI:  python -m playmcp_server.db.build_bottom_items --images-dir <디렉토리> \
          [--dest data/items_bottom.db]

--images-dir 는 상위 디렉토리를 가리키고, 빌더는 그 아래
`<images-dir>/items/bottom_*.png` 를 스캔한다(scripts/upload_item_images.py 와
동일한 관례).
"""

from __future__ import annotations

import argparse
import logging
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts.build_items_manifest import COLORS

logger = logging.getLogger("playmcp_server.db.build_bottom_items")

_DATA = Path(__file__).resolve().parent.parent / "data"
_R2_BASE = "https://pub-15ec30a1728645b1ae95276a40c698d4.r2.dev/items"

# 16색: build_items_manifest.COLORS(한글, 영어, 슬러그) 를 단일 출처로 재사용
COLOR_SLUG_TO_KR: dict[str, str] = {slug: kr for kr, _, slug in COLORS}

# 기장 슬러그 → 우리 표기
LENGTH_SLUG_TO_KR: dict[str, str] = {"long": "롱", "mid": "미디", "short": "숏"}

# subcategory → gender
SUBCATEGORY_TO_GENDER: dict[str, str] = {"pants": "공용", "skirt": "여성"}

# 기장(길이) 기반 계절(단일값). 원격과 동일한 저장값(SEASON_DB) 사용.
LENGTH_TO_SEASON: dict[str, str] = {
    "숏": "summer",
    "미디": "spring_fall",
    "롱": "winter",
}

_FILENAME_RE = re.compile(
    r"^bottom_(?P<subcategory>pants|skirt)_(?P<color_slug>[a-z]+)_"
    r"(?P<length_slug>long|mid|short)$"
)


class ParseError(ValueError):
    """파일명이 규약(bottom_{subcategory}_{color_slug}_{length_slug}) 을 벗어났을 때."""


def parse_filename(stem: str) -> dict[str, str]:
    """파일명 stem → {subcategory, color_slug, length_slug}. 위반 시 ParseError."""
    m = _FILENAME_RE.match(stem)
    if not m:
        raise ParseError(f"파일명 규약 불일치: {stem!r}")
    return m.groupdict()


def build_row(stem: str, *, now: str) -> dict:
    """파일명 stem → bottom_items 행 dict. 위반 시 ParseError(parse_filename 전파)."""
    parsed = parse_filename(stem)
    subcategory = parsed["subcategory"]
    color_slug = parsed["color_slug"]
    length_slug = parsed["length_slug"]

    color = COLOR_SLUG_TO_KR.get(color_slug)
    if color is None:
        raise ParseError(f"미매핑 색 슬러그: {color_slug!r} ({stem})")

    length = LENGTH_SLUG_TO_KR[length_slug]
    gender = SUBCATEGORY_TO_GENDER[subcategory]
    season = LENGTH_TO_SEASON[length]

    return {
        "id": stem,
        "category": "bottom",
        "subcategory": subcategory,
        "color": color,
        "length": length,
        "gender": gender,
        "season": season,
        "image_url": f"{_R2_BASE}/{stem}.webp",
        "source": "items-gen",
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }


_SCHEMA = """
CREATE TABLE IF NOT EXISTS bottom_items (
  id          TEXT PRIMARY KEY,   -- 파일명 stem, 예: 'bottom_pants_black_long'
  category    TEXT NOT NULL,      -- 항상 'bottom'
  subcategory TEXT NOT NULL,      -- 'pants' | 'skirt'
  color       TEXT NOT NULL,      -- 한글 16색
  length      TEXT NOT NULL,      -- '숏' | '미디' | '롱'
  gender      TEXT NOT NULL,      -- '공용' | '여성'
  season      TEXT NOT NULL,      -- 'summer' | 'spring_fall' | 'winter' (단일값)
  image_url   TEXT NOT NULL,      -- R2 webp URL
  source      TEXT NOT NULL,      -- 'items-gen'
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  deleted_at  TEXT                -- soft delete (NULL = 활성)
);
CREATE INDEX IF NOT EXISTS idx_bottom_items_color
  ON bottom_items(color) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bottom_items_gender
  ON bottom_items(gender) WHERE deleted_at IS NULL;
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """bottom_items 테이블·인덱스를 생성한다(멱등)."""
    conn.executescript(_SCHEMA)


_COLS = (
    "id,category,subcategory,color,length,gender,season,image_url,source,"
    "created_at,updated_at,deleted_at"
)
_INSERT = (
    f"INSERT OR REPLACE INTO bottom_items ({_COLS}) VALUES ("
    ":id,:category,:subcategory,:color,:length,:gender,:season,:image_url,"
    ":source,:created_at,:updated_at,:deleted_at)"
)


def iter_png_files(images_dir: Path) -> list[Path]:
    """<images_dir>/items/bottom_*.png 를 정렬해 반환."""
    return sorted((Path(images_dir) / "items").glob("bottom_*.png"))


def build(images_dir: Path, dest: Path) -> tuple[int, int]:
    """images_dir 아래 bottom_*.png 를 스캔해 bottom_items 로 적재.

    Returns (loaded, skipped). 멱등: 테이블 생성 후 DELETE·재적재.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    loaded = skipped = 0
    conn = sqlite3.connect(dest)
    try:
        init_schema(conn)
        conn.execute("DELETE FROM bottom_items")
        buf: list[dict] = []
        for fp in iter_png_files(images_dir):
            try:
                row = build_row(fp.stem, now=now)
            except ParseError as e:
                skipped += 1
                logger.warning("스킵 %s: %s", fp.name, e)
                continue
            buf.append(row)
        if buf:
            conn.executemany(_INSERT, buf)
            loaded += len(buf)
        conn.commit()
    finally:
        conn.close()
    return loaded, skipped


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="AI 생성 하의 제품샷 → bottom_items")
    ap.add_argument(
        "--images-dir", required=True,
        help="상위 디렉토리(그 아래 items/bottom_*.png 를 스캔)",
    )
    ap.add_argument("--dest", default=str(_DATA / "items_bottom.db"))
    args = ap.parse_args()

    loaded, skipped = build(Path(args.images_dir), Path(args.dest))
    logger.info(
        "bottom_items 적재: loaded=%d skipped=%d → %s", loaded, skipped, args.dest
    )


if __name__ == "__main__":
    main()
