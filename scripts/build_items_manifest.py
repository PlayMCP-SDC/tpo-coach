"""상의·아우터 단품 이미지 생성 매니페스트 빌더.

DB 를 쓰지 않는다. 조합 표(아래 상수)만으로 (part, type, color, variant) 를
전개해 CSV 를 만든다. 이 CSV 를 run_items_gen_cuda.py 가 소비해 이미지를 만든다.

파일명 규약 = 이미지 카탈로그의 단일 출처:
    {part}_{type}_{color_slug}[_{variant}].png
  예) top_tshirt_black_long.png / outer_coat_navy_long.png

생성:
    python scripts/build_items_manifest.py --out manifest_items.csv        # 전체(320)
    python scripts/build_items_manifest.py --out manifest_top.csv --part top  # 상의만

"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

# 16색: (한글 라벨, 프롬프트 영어, 파일명 슬러그). 한글은 추후 색 매칭용으로 보존.
COLORS: tuple[tuple[str, str, str], ...] = (
    ("검정", "black", "black"),
    ("흰색", "white", "white"),
    ("회색", "grey", "grey"),
    ("남색", "navy", "navy"),
    ("파랑", "blue", "blue"),
    ("하늘색", "sky blue", "skyblue"),
    ("청록", "teal", "teal"),
    ("초록", "green", "green"),
    ("카키", "khaki", "khaki"),
    ("노랑", "yellow", "yellow"),
    ("주황", "orange", "orange"),
    ("빨강", "red", "red"),
    ("분홍", "pink", "pink"),
    ("보라", "purple", "purple"),
    ("갈색", "brown", "brown"),
    ("베이지", "beige", "beige"),
)

# 상의: 소매 축. (type 슬러그, 프롬프트 의류구, [변형...]).
# 의류구엔 종류를 눈으로 구분시킬 시각 특징을 박아 셔츠/블라우스 혼동을 막는다.
TOP_TYPES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("tshirt", "cotton t-shirt with crew neck", ("long", "short")),
    ("shirt", "button-up shirt with collar and button placket", ("long", "short")),
    ("blouse", "women's chiffon blouse with delicate draped fabric",
     ("long", "short")),
    ("knit", "knitted sweater with visible knit texture", ("long",)),
    ("hoodie", "hooded sweatshirt with hood and kangaroo pocket", ("long",)),
    ("top", "women's sleeveless top", ("sleeveless",)),
    ("bratop", "cropped athletic bra top", ("sleeveless",)),
)

# 아우터: 길이 축.
OUTER_TYPES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("coat", "tailored overcoat", ("normal", "long")),
    ("cardigan", "knitted cardigan with button front", ("normal", "long")),
    ("padding", "padded puffer jacket", ("normal", "long")),
    ("jacket", "tailored jacket", ("normal",)),
    ("jumper", "casual blouson jumper jacket", ("normal",)),
    ("zipup", "zip-up track jacket", ("normal",)),
    ("vest", "sleeveless vest", ("normal",)),
)

# 변형 슬러그 → 프롬프트 수식어(의류구 앞에 붙는다). '' 이면 의류구가 형태를 이미 내포.
VARIANT_PHRASE: dict[str, str] = {
    "long": "long-sleeve",       # 상의
    "short": "short-sleeve",     # 상의
    "sleeveless": "",            # 상의(의류구가 이미 민소매)
    "normal": "hip-length",      # 아우터
    # 아우터 'long' 은 소매 long 과 슬러그가 겹치므로 파트로 구분해 별도 처리
}
_OUTER_LONG_PHRASE = "long full-length"

_TEMPLATE = (
    "product photograph of a single {desc}, isolated on a plain white "
    "background, ghost mannequin invisible mannequin effect, centered, "
    "front view, no person, no model, no face, studio lighting, "
    "photorealistic, high detail fabric texture, e-commerce catalog style"
)

_COLS = ("filename", "part", "type", "color", "variant", "seed", "prompt")


def _variant_phrase(part: str, variant: str) -> str:
    if part == "outer" and variant == "long":
        return _OUTER_LONG_PHRASE
    return VARIANT_PHRASE[variant]


def build_prompt(part: str, garment: str, color_en: str, variant: str) -> str:
    """사람 없는 제품 카탈로그 컷 프롬프트."""
    phrase = _variant_phrase(part, variant)
    desc = " ".join(x for x in (phrase, color_en, garment) if x)
    return _TEMPLATE.format(desc=desc)


def _seed(filename: str) -> int:
    """파일명에서 결정적으로 뽑은 32비트 시드 — 재실행해도 같은 CSV."""
    return int(hashlib.sha256(filename.encode()).hexdigest()[:8], 16)


def iter_rows(part: str) -> list[dict]:
    """part('top'|'outer') 의 (type × color × variant) 전개 행 목록."""
    table = TOP_TYPES if part == "top" else OUTER_TYPES
    rows: list[dict] = []
    for type_slug, garment, variants in table:
        for ko, color_en, color_slug in COLORS:
            for variant in variants:
                filename = f"{part}_{type_slug}_{color_slug}_{variant}.png"
                rows.append({
                    "filename": filename,
                    "part": part,
                    "type": type_slug,
                    "color": ko,          # 한글 16색 — 추후 색 매칭용
                    "variant": variant,
                    "seed": _seed(filename),
                    "prompt": build_prompt(part, garment, color_en, variant),
                })
    return rows


def build_rows(part: str) -> list[dict]:
    """part 인자('top'|'outer'|'all')에 맞는 전체 행."""
    if part == "all":
        return iter_rows("top") + iter_rows("outer")
    return iter_rows(part)


def write_csv(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(_COLS))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="상의·아우터 생성 매니페스트 빌더")
    ap.add_argument("--out", required=True)
    ap.add_argument("--part", choices=("top", "outer", "all"), default="all")
    args = ap.parse_args()
    rows = build_rows(args.part)
    write_csv(rows, Path(args.out))
    print(f"매니페스트 {len(rows)}행 → {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
