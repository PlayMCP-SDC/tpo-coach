"""K-Fashion(AI-Hub 71501 '의류 통합 데이터') 라벨 JSON → 정규화된 clothing_items 행.

라벨 JSON 1개 = 개별 의류 1점. 필요한 필드만 뽑아 우리 어휘로 정규화한다:
- gender:   MALE/FEMALE            → 남성/여성
- category: metadata.clothes.type  → top/bottom/outer/dress (+ subcategory)
- color:    metadata.clothes.color → 우리 16색(정규화, 복합 유지)
- season:   metadata.clothes.season
- image_path / polygon 유무

사용:
  python scripts/parse_kfashion_labels.py <라벨디렉토리> [<라벨디렉토리> ...] \
      [--out clothing_items.csv]
검증(적재 전): 정규화 통계 + 미매핑 색 토큰을 출력한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

# 영문 색 라벨 → 우리 16색 (dataset 라벨은 아래 12색만 등장. 소문자/오타 흡수)
COLOR_EN_TO_KR: dict[str, str] = {
    "black": "검정", "white": "흰색", "gray": "회색", "grey": "회색",
    "blue": "파랑", "beige": "베이지", "brown": "갈색", "green": "초록",
    "pink": "분홍", "red": "빨강", "purple": "보라", "yellow": "노랑",
    "orange": "주황",
}

GENDER_MAP: dict[str, str] = {"MALE": "남성", "FEMALE": "여성"}

# metadata.clothes.type 그룹 코드 → 우리 category
GROUP_TO_CATEGORY: dict[str, str] = {
    "top": "top", "bottom": "bottom", "outer": "outer",
    "onepiece": "dress", "dress": "dress", "jumpsuit": "dress",
}

SEASON_MAP: dict[str, str] = {
    "spring&fall": "spring_fall", "summer": "summer", "winter": "winter",
}


def _strip_digits(s: str) -> str:
    """'02top' → 'top', '04shirt' → 'shirt'."""
    return re.sub(r"^\d+", "", s)


def parse_type(type_str: str) -> tuple[str, str]:
    """'02top_04shirt' → ('top', 'shirt'), '04bottom_01pants' → ('bottom','pants')."""
    parts = (type_str or "").split("_")
    group = _strip_digits(parts[0]) if parts else ""
    sub = _strip_digits(parts[1]) if len(parts) > 1 else ""
    return GROUP_TO_CATEGORY.get(group, group), sub


def normalize_colors(raw: str | None) -> tuple[list[str], list[str]]:
    """'White,Blue' → (['흰색','파랑'], []). 반환: (매핑된 색, 미매핑 토큰)."""
    if not raw:
        return [], []
    mapped: list[str] = []
    unmapped: list[str] = []
    for tok in raw.split(","):
        key = tok.strip().lower()
        if not key:
            continue
        kr = COLOR_EN_TO_KR.get(key)
        if kr:
            if kr not in mapped:
                mapped.append(kr)
        else:
            unmapped.append(tok.strip())
    return mapped, unmapped


def parse_label(path: Path) -> dict[str, object] | None:
    """라벨 JSON 1개 → 정규화 row dict. 필수 필드 없으면 None."""
    d = json.loads(path.read_text(encoding="utf-8"))
    ds = d.get("dataset", {})
    model = d.get("metadata.model", {})
    clothes = d.get("metadata.clothes", {})

    category, subcategory = parse_type(clothes.get("metadata.clothes.type", ""))
    colors, unmapped = normalize_colors(clothes.get("metadata.clothes.color"))
    ann = d.get("annotation", [])
    has_polygon = any(
        a.get("annotation_type") == "Polygon" and a.get("annotation_point")
        for a in ann
    )
    return {
        "id": ds.get("dataset.id"),
        "name": ds.get("dataset.name"),
        "category": category,
        "subcategory": subcategory,
        "gender": GENDER_MAP.get(model.get("metadata.model.gender", ""), "공용"),
        "color_primary": colors[0] if colors else "",
        "colors": ",".join(colors),
        "season": SEASON_MAP.get(clothes.get("metadata.clothes.season", ""), ""),
        "image_path": ds.get("dataset.image_path", "").lstrip("./"),
        "width": ds.get("dataset.width"),
        "height": ds.get("dataset.height"),
        "has_polygon": has_polygon,
        "_unmapped_colors": unmapped,
    }


FIELDS = [
    "id", "name", "category", "subcategory", "gender",
    "color_primary", "colors", "season", "image_path",
    "width", "height", "has_polygon",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+", help="라벨 JSON 디렉토리")
    ap.add_argument("--out", default="", help="CSV 출력 경로(생략 시 통계만)")
    args = ap.parse_args()

    rows: list[dict[str, object]] = []
    unmapped_all: Counter[str] = Counter()
    files = [p for d in args.dirs for p in Path(d).rglob("*.json")]
    for p in files:
        row = parse_label(p)
        if row is None:
            continue
        unmapped_all.update(row.pop("_unmapped_colors"))  # type: ignore[arg-type]
        rows.append(row)

    # 통계
    by_cat = Counter(f"{r['category']}/{r['subcategory']}" for r in rows)
    by_gender = Counter(r["gender"] for r in rows)
    no_color = sum(1 for r in rows if not r["colors"])
    no_poly = sum(1 for r in rows if not r["has_polygon"])
    print(f"총 {len(rows)}건 (파일 {len(files)})")
    print("category/subcategory:", dict(by_cat))
    print("gender:", dict(by_gender))
    print("색 없음:", no_color, "| 폴리곤 없음:", no_poly)
    print("미매핑 색 토큰:", dict(unmapped_all) or "없음 ✅")

    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        print(f"→ CSV 저장: {args.out} ({len(rows)}행)")
    else:
        print("\n샘플 3건:")
        keys = ("id", "category", "subcategory", "gender", "colors", "season")
        for r in rows[:3]:
            print(" ", {k: r[k] for k in keys})


if __name__ == "__main__":
    sys.exit(main())
