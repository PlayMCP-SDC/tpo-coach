"""AI 생성 상의·아우터(top/outer) 제품샷 → 독립 SQLite 카탈로그(top_items) 빌더.

로컬 이미지 파일이 없다 — `scripts.build_items_manifest.iter_rows('top'/'outer')`
로 (type × color × variant) 조합(160+160=320)을 직접 전개해 적재한다. 이미지는
이미 tpo-clothing R2 버킷에 존재한다(images-gen 파이프라인 별도 실행 완료) —
이 빌더는 업로드하지 않고 URL 만 구성한다.

CLI:  python -m playmcp_server.db.build_top_items [--dest data/items_top.db]
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts.build_items_manifest import iter_rows

logger = logging.getLogger("playmcp_server.db.build_top_items")

_DATA = Path(__file__).resolve().parent.parent / "data"
_R2_BASE = "https://pub-7c064d244eba466f91a26ad935d358ff.r2.dev/items"

# subcategory → gender. 명시되지 않은 나머지는 '공용'.
_FEMALE_SUBCATEGORIES: frozenset[str] = frozenset({"blouse", "bratop", "top"})

# 아우터 subcategory → season (variant 무관, subcategory 만으로 결정).
_OUTER_WINTER: frozenset[str] = frozenset({"padding", "coat"})
_OUTER_SPRING_FALL: frozenset[str] = frozenset(
    {"cardigan", "jacket", "jumper", "zipup", "vest"}
)

# 상의 subcategory → season(길이 무관 규칙).
_TOP_SPRING_FALL_LONG: frozenset[str] = frozenset({"tshirt", "shirt", "blouse"})


def _gender_for(subcategory: str) -> str:
    return "여성" if subcategory in _FEMALE_SUBCATEGORIES else "공용"


def _top_season(subcategory: str, variant: str) -> str:
    if variant in ("short", "sleeveless"):
        return "summer"
    if (variant == "long" and subcategory in _TOP_SPRING_FALL_LONG) or (
        subcategory == "hoodie"
    ):
        return "spring_fall"
    if subcategory == "knit":
        return "winter"
    raise ValueError(
        f"미분류 top 계절: subcategory={subcategory!r} variant={variant!r}"
    )


def _outer_season(subcategory: str) -> str:
    if subcategory in _OUTER_WINTER:
        return "winter"
    if subcategory in _OUTER_SPRING_FALL:
        return "spring_fall"
    raise ValueError(f"미분류 outer 계절: subcategory={subcategory!r}")


def build_row(part: str, manifest_row: dict, *, now: str) -> dict:
    """매니페스트 한 행(part='top'|'outer') → top_items 행 dict."""
    subcategory = manifest_row["type"]
    variant = manifest_row["variant"]
    color = manifest_row["color"]
    stem = Path(manifest_row["filename"]).stem

    season = _top_season(subcategory, variant) if part == "top" else _outer_season(
        subcategory
    )
    gender = _gender_for(subcategory)

    return {
        "id": stem,
        "category": part,
        "subcategory": subcategory,
        "color": color,
        "variant": variant,
        "gender": gender,
        "season": season,
        "image_url": f"{_R2_BASE}/{stem}.webp",
        "source": "items-gen",
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }


_SCHEMA = """
CREATE TABLE IF NOT EXISTS top_items (
  id          TEXT PRIMARY KEY,   -- 파일명 stem, 예: 'top_tshirt_black_long'
  category    TEXT NOT NULL,      -- 'top' | 'outer'
  subcategory TEXT NOT NULL,      -- tshirt/shirt/blouse/knit/hoodie/top/bratop/
                                   -- coat/cardigan/padding/jacket/jumper/zipup/vest
  color       TEXT NOT NULL,      -- 한글 16색
  variant     TEXT NOT NULL,      -- long/short/sleeveless/normal
  gender      TEXT NOT NULL,      -- '공용' | '여성'
  season      TEXT NOT NULL,      -- 'summer' | 'spring_fall' | 'winter' (단일값)
  image_url   TEXT NOT NULL,      -- R2 webp URL
  source      TEXT NOT NULL,      -- 'items-gen'
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  deleted_at  TEXT                -- soft delete (NULL = 활성)
);
CREATE INDEX IF NOT EXISTS idx_top_items_color
  ON top_items(color) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_top_items_gender
  ON top_items(gender) WHERE deleted_at IS NULL;
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """top_items 테이블·인덱스를 생성한다(멱등)."""
    conn.executescript(_SCHEMA)


_COLS = (
    "id,category,subcategory,color,variant,gender,season,image_url,source,"
    "created_at,updated_at,deleted_at"
)
_INSERT = (
    f"INSERT OR REPLACE INTO top_items ({_COLS}) VALUES ("
    ":id,:category,:subcategory,:color,:variant,:gender,:season,:image_url,"
    ":source,:created_at,:updated_at,:deleted_at)"
)


def build(dest: Path) -> int:
    """iter_rows('top')+iter_rows('outer') 전체(320) 를 top_items 로 적재.

    Returns: 적재 행 수. 멱등: 테이블 생성 후 DELETE·재적재.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = sqlite3.connect(dest)
    try:
        init_schema(conn)
        conn.execute("DELETE FROM top_items")
        buf: list[dict] = [
            build_row("top", r, now=now) for r in iter_rows("top")
        ] + [build_row("outer", r, now=now) for r in iter_rows("outer")]
        conn.executemany(_INSERT, buf)
        conn.commit()
        return len(buf)
    finally:
        conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="AI 생성 상의·아우터 제품샷 → top_items")
    ap.add_argument("--dest", default=str(_DATA / "items_top.db"))
    args = ap.parse_args()

    loaded = build(Path(args.dest))
    logger.info("top_items 적재: loaded=%d → %s", loaded, args.dest)


if __name__ == "__main__":
    main()
