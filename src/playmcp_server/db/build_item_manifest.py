"""clothing_items → AI 제품샷 생성 매니페스트.

clothing_items 는 category/subcategory/color(16색)/length 를 이미 갖고 있어
라벨 JSON 조인이 필요 없다. 제품샷은 (category, subcategory, color, length) 가
같으면 사실상 동일하므로 그 distinct 조합당 1장만 생성한다(수백 장). 각
clothing_items 행은 자기 조합의 대표 이미지를 가리킨다. length 가 NULL 인 종류
(아우터·원피스 등)는 (category, subcategory, color) 만으로 접힌다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import logging
import sqlite3
import sys
from pathlib import Path

logger = logging.getLogger("playmcp_server.db.build_item_manifest")
_DATA = Path(__file__).resolve().parent.parent / "data"

_MANIFEST_COLS = (
    "category", "subcategory", "color", "length", "seed", "filename", "prompt"
)

# 16색 한글 → 영어 (키 집합은 color_rules.NAMED_COLORS 와 일치 — 테스트가 강제)
COLOR16_EN: dict[str, str] = {
    "검정": "black", "흰색": "white", "회색": "grey", "남색": "navy",
    "파랑": "blue", "하늘색": "sky blue", "청록": "teal", "초록": "green",
    "카키": "khaki", "노랑": "yellow", "주황": "orange", "빨강": "red",
    "분홍": "pink", "보라": "purple", "갈색": "brown", "베이지": "beige",
}

# subcategory(71501 영문) → 프롬프트용 의류 명사
GARMENT_EN: dict[str, str] = {
    "shirt": "button-up shirt", "t-shirt": "t-shirt", "sweater": "knit sweater",
    "blouse": "blouse", "vest": "vest",
    "pants": "trousers", "skirt": "skirt",
    "coat": "coat", "jacket": "jacket", "jumper": "bomber jacket",
    "cardigan": "cardigan",
    "dress": "dress", "jumpsuit": "jumpsuit",
}

# 기장(숏|미디|롱) → 키 슬러그
LEN_EN: dict[str, str] = {"숏": "short", "미디": "mid", "롱": "long"}

# 기장 → 프롬프트 수식어 (종류별로 자연스럽게). '' 이면 수식어 생략.
_LEN_PHRASE: dict[str, dict[str, str]] = {
    "pants": {"숏": "short", "미디": "cropped ankle-length", "롱": "full-length"},
    "skirt": {"숏": "mini", "미디": "midi knee-length", "롱": "long maxi"},
}
_LEN_PHRASE_DEFAULT = {"숏": "cropped", "미디": "", "롱": "long"}


def item_key(
    category: str, subcategory: str, color: str, length: str | None = None
) -> str:
    """이미지 파일명·R2 키·URL 의 단일 출처. ASCII 안정 키.

    length 가 있으면 접미사로 붙인다(bottom_pants_black_long). NULL 이면 생략.
    """
    color_slug = COLOR16_EN[color].replace(" ", "-")
    base = f"{category}_{subcategory}_{color_slug}"
    return f"{base}_{LEN_EN[length]}" if length in LEN_EN else base


def item_prompt(
    category: str, subcategory: str, color: str, length: str | None = None
) -> str:
    """사람 없는 제품 카탈로그 컷 프롬프트. length 있으면 기장 수식어 포함."""
    garment = GARMENT_EN.get(subcategory, subcategory)
    color_en = COLOR16_EN[color]
    phrase = _LEN_PHRASE.get(subcategory, _LEN_PHRASE_DEFAULT).get(length or "", "")
    desc = f"{phrase} {color_en} {garment}".strip()
    return (
        f"product photograph of a single {desc}, "
        "isolated on a plain white background, ghost mannequin invisible "
        "mannequin effect, centered, front view, no person, no model, "
        "no face, studio lighting, photorealistic, high detail fabric "
        "texture, e-commerce catalog style"
    )


def iter_manifest_rows(
    conn: sqlite3.Connection, category: str | None = None
) -> list[dict]:
    """distinct (category, subcategory, color, length) → 매니페스트 행 목록.

    length 가 NULL 인 종류는 (category, subcategory, color) 로 접힌다.
    """
    where = ["color IS NOT NULL", "subcategory IS NOT NULL", "deleted_at IS NULL"]
    params: list[object] = []
    if category:
        where.append("category = ?")
        params.append(category)
    sql = (
        "SELECT DISTINCT category, subcategory, color, length FROM clothing_items "
        "WHERE " + " AND ".join(where)
        + " ORDER BY category, subcategory, color, length"
    )
    out: list[dict] = []
    for cat, sub, color, length in conn.execute(sql, params):
        if color not in COLOR16_EN:  # 방어: 미매핑 색(예 'Mixed') 스킵
            continue
        key = item_key(cat, sub, color, length)
        out.append({
            "category": cat,
            "subcategory": sub,
            "color": color,  # 한글 16색 — 서빙 시 clothing_items.color 와 매칭
            "length": length,  # 숏|미디|롱|None
            "seed": int(hashlib.sha256(key.encode()).hexdigest()[:8], 16),
            "filename": f"items/{key}.png",
            "prompt": item_prompt(cat, sub, color, length),
        })
    return out


def build(
    conn: sqlite3.Connection, out_csv: Path, category: str | None = None
) -> int:
    """매니페스트 CSV 를 쓰고 행 수를 반환한다."""
    rows = iter_manifest_rows(conn, category)
    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(_MANIFEST_COLS))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="clothing_items → 제품샷 매니페스트")
    ap.add_argument("--db", default=str(_DATA / "clothing.db"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--category", default=None, help="예: bottom (생략=전체)")
    args = ap.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        n = build(conn, Path(args.out), args.category)
    finally:
        conn.close()
    logger.info("매니페스트 %d행 → %s", n, args.out)


if __name__ == "__main__":
    main()
