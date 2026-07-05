"""서빙용 경량 clothing.db 빌드 — AI 생성 이미지가 있는 행만 담는다.

manifest.csv 의 id 를 기준으로:
  ① 기존 속성(기장·소매·소재·fit 등)은 원본 clothing.db 에서 그대로 복사
  ② gender + 슬롯별 색상 4컬럼(16색 정규화)은 manifest 에서 병합 (신규 컬럼)
  ③ image_url 은 R2 평면 키 규약 `<url-base>/<id>.png` 로 교체
  ④ 계절 배타 배정 + 재배정 — 아래 "계절 배타 배정" 단락 참고
이미지 파일이 실제 존재하는 행만 넣는다(생성 실패·스팟체크 탈락 자동 제외).
clothing_items / item_colors 는 일단 그대로 복사한다 — ⚠️ 아이템 이미지 교체는
별도 단계(설계 문서 §5). 완료 전 배포 시 아이템 이미지 노출 금지.

계절 배타 배정(재배정):
  AI 생성 이미지는 manifest 의 season 대로 계절별 프롬프트로 생성됐지만, 배정을
  그대로 믿을 수 없는 행이 있다(예: 봄가을에 민소매 여름룩). 원본 속성 신호로
  서빙 계절을 재결정하고, 결정된 계절의 fit 컬럼만 남기고 나머지 두 계절의 fit
  컬럼은 0 으로 덮어써 "정확히 한 계절에만 노출"을 보장한다(sample_outfits 는
  `{fit_col} >= 1` 필터라 0 이면 절대 나오지 않음).

  결정 우선순위:
    1) 겨울 신호(outer_category=='패딩' 또는 소재에 '퍼'/'무스탕'/'플리스' 포함)
       → '겨울' (퍼/패딩은 시각 지배적이라 민소매 신호와 겹쳐도 겨울 우선)
    2) 여름 신호(top/dress 소매 '민소매'|'캡' 또는 top_category=='브라탑')
       → '여름'
    3) 그 외 → manifest 의 season 그대로

  재배정으로 계절이 바뀐 행은 새 계절의 fit 값이 원본 0/NULL 이어도 2군(후순위)
  으로 승격해 서빙에 포함시킨다(원본 값이 1/2 면 그대로 유지).

사용:
  python3 scripts/build_serving_db.py \
      --manifest /Users/doo._.hyun/Study/Project/DressUp/Ai-image/manifest.csv \
      --images-dir /Users/doo._.hyun/Study/Project/DressUp/Ai-image \
      --out /tmp/clothing_serving.db \
      [--url-base https://pub-15ec30a1728645b1ae95276a40c698d4.r2.dev]
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from collections import Counter

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..", "src")
)
from playmcp_server.db.season_fit import SEASON_FIT_COLS  # noqa: E402

SRC_DB = os.path.join(
    os.path.dirname(__file__), "..", "src", "playmcp_server", "data", "clothing.db"
)
NEW_COLS = ("gender", "top_color", "bottom_color", "outer_color", "dress_color")

_FUR_MATERIALS = ("퍼", "무스탕", "플리스")
_SUMMER_SLEEVES = ("민소매", "캡")


def _has_fur(vals: dict) -> bool:
    """퍼/무스탕/플리스 신호 — top/bottom/outer/dress 소재 중 하나라도 부분 포함."""
    for col in ("top_material", "bottom_material", "outer_material", "dress_material"):
        mat = vals.get(col)
        if mat and any(f in mat for f in _FUR_MATERIALS):
            return True
    return False


def decide_season(vals: dict, manifest_season: str) -> str:
    """원본 속성 신호로 서빙 계절 결정 (겨울 > 여름 > manifest 순)."""
    is_winter = vals.get("outer_category") == "패딩" or _has_fur(vals)
    if is_winter:
        return "겨울"
    is_summer = (
        vals.get("top_sleeve") in _SUMMER_SLEEVES
        or vals.get("dress_sleeve") in _SUMMER_SLEEVES
        or vals.get("top_category") == "브라탑"
    )
    if is_summer:
        return "여름"
    return manifest_season


def apply_season_exclusivity(vals: dict, season: str) -> None:
    """결정된 계절만 fit>=1 남기고 나머지 계절 fit 은 0 으로 — 배타 배정 인코딩."""
    fit_col = SEASON_FIT_COLS[season]
    original = vals.get(fit_col)
    vals[fit_col] = original if original in (1, 2) else 2
    for other_season, other_col in SEASON_FIT_COLS.items():
        if other_season != season:
            vals[other_col] = 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--images-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--src-db", default=SRC_DB)
    ap.add_argument(
        "--url-base",
        default="https://pub-15ec30a1728645b1ae95276a40c698d4.r2.dev",
    )
    args = ap.parse_args()

    with open(args.manifest, newline="") as f:
        manifest = list(csv.DictReader(f))
    have = [
        r for r in manifest
        if os.path.exists(os.path.join(args.images_dir, r["filename"]))
    ]
    missing = len(manifest) - len(have)
    print(
        f"매니페스트 {len(manifest)}행 / 이미지 존재 {len(have)}행 (누락 {missing})",
        file=sys.stderr,
    )
    if not have:
        sys.exit("이미지가 하나도 없습니다 — 배치 생성 먼저 실행하세요.")

    if os.path.exists(args.out):
        os.remove(args.out)
    src = sqlite3.connect(f"file:{args.src_db}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    dst = sqlite3.connect(args.out)

    # 원본 스키마(테이블·인덱스) 그대로 재생성
    for (ddl,) in src.execute(
        "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL "
        "AND name NOT LIKE 'sqlite_%'"
    ):
        dst.execute(ddl)
    existing_cols = {r[1] for r in dst.execute("PRAGMA table_info(outfits)")}
    for col in NEW_COLS:
        if col not in existing_cols:
            dst.execute(f"ALTER TABLE outfits ADD COLUMN {col} TEXT")

    # ① 원본 행 복사 + ② manifest 병합 + ③ image_url 교체 + ④ 계절 배타 배정
    src_cols = [r[1] for r in src.execute("PRAGMA table_info(outfits)")]
    n = 0
    move_counter: Counter[str] = Counter()
    final_season_counter: Counter[str] = Counter()
    for m in have:
        row = src.execute("SELECT * FROM outfits WHERE id=?", (m["id"],)).fetchone()
        if row is None:
            print(f"경고: 원본에 없는 id {m['id']} — 건너뜀", file=sys.stderr)
            continue
        vals = dict(zip(src_cols, tuple(row), strict=True))
        vals["image_url"] = f"{args.url_base}/{m['id']}.png"
        for col in NEW_COLS:
            vals[col] = m[col] or None

        manifest_season = m["season"]
        serving_season = decide_season(vals, manifest_season)
        apply_season_exclusivity(vals, serving_season)
        final_season_counter[serving_season] += 1
        if serving_season == manifest_season:
            move_counter["이동없음"] += 1
        else:
            move_counter[f"{manifest_season}→{serving_season}"] += 1

        cols = ", ".join(vals)
        marks = ", ".join("?" for _ in vals)
        dst.execute(
            f"INSERT INTO outfits ({cols}) VALUES ({marks})", list(vals.values())
        )
        n += 1

    # 아이템 테이블은 일단 그대로 (교체는 별도 단계)
    for table in ("clothing_items", "item_colors"):
        for row in src.execute(f"SELECT * FROM {table}"):
            marks = ", ".join("?" for _ in row)
            dst.execute(f"INSERT INTO {table} VALUES ({marks})", tuple(row))

    dst.commit()
    counts = dst.execute(
        "SELECT COUNT(*), COUNT(DISTINCT style) FROM outfits"
    ).fetchone()
    print(
        f"완료 → {args.out}: outfits {counts[0]}행 / 스타일 {counts[1]}종",
        file=sys.stderr,
    )
    print(
        "최종 계절별 행 수: "
        + ", ".join(f"{s} {c}" for s, c in sorted(final_season_counter.items())),
        file=sys.stderr,
    )
    print(
        "재배정 이동 내역: "
        + ", ".join(
            f"{k} {v}"
            for k, v in sorted(
                move_counter.items(), key=lambda kv: (kv[0] == "이동없음", kv[0])
            )
        ),
        file=sys.stderr,
    )
    dst.close()
    src.close()


if __name__ == "__main__":
    main()
