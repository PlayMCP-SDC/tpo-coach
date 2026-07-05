"""서빙용 경량 clothing.db 빌드 — AI 생성 이미지가 있는 행만 담는다.

manifest.csv 의 id 를 기준으로:
  ① 기존 속성(기장·소매·소재·fit 등)은 원본 clothing.db 에서 그대로 복사
  ② gender + 슬롯별 색상 4컬럼(16색 정규화)은 manifest 에서 병합 (신규 컬럼)
  ③ image_url 은 R2 평면 키 규약 `<url-base>/<id>.png` 로 교체
이미지 파일이 실제 존재하는 행만 넣는다(생성 실패·스팟체크 탈락 자동 제외).
clothing_items / item_colors 는 일단 그대로 복사한다 — ⚠️ 아이템 이미지 교체는
별도 단계(설계 문서 §5). 완료 전 배포 시 아이템 이미지 노출 금지.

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

SRC_DB = os.path.join(
    os.path.dirname(__file__), "..", "src", "playmcp_server", "data", "clothing.db"
)
NEW_COLS = ("gender", "top_color", "bottom_color", "outer_color", "dress_color")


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

    # ① 원본 행 복사 + ② manifest 병합 + ③ image_url 교체
    src_cols = [r[1] for r in src.execute("PRAGMA table_info(outfits)")]
    n = 0
    for m in have:
        row = src.execute("SELECT * FROM outfits WHERE id=?", (m["id"],)).fetchone()
        if row is None:
            print(f"경고: 원본에 없는 id {m['id']} — 건너뜀", file=sys.stderr)
            continue
        vals = dict(zip(src_cols, tuple(row), strict=True))
        vals["image_url"] = f"{args.url_base}/{m['id']}.png"
        for col in NEW_COLS:
            vals[col] = m[col] or None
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
    dst.close()
    src.close()


if __name__ == "__main__":
    main()
