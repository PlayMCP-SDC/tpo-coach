# clothing_items 제품샷 이미지 파이프라인 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `clothing_items`(개별 의류)의 대표 제품샷을 AI로 생성해 `recommend_bottoms` 가 라이선스 안전한 이미지를 붙일 수 있게 한다.

**Architecture:** PR #17 의 outfits 파이프라인(매니페스트 → 배치 생성 → 서빙 반영)을 개별 의류용으로 옮긴다. 단, `clothing_items` 는 이미 `category/subcategory/color(16색)/gender` 를 DB 에 갖고 있어 **K-Fashion 라벨 JSON 조인이 불필요**하다(outfits 와의 결정적 차이). 제품샷은 "검정 팬츠" 처럼 상호교환 가능하므로 이미지 정체성을 **distinct (category, subcategory, color)** 로 접어 수백 장만 생성한다(55,056장 개별 생성이 아님). 서빙 DB 는 컬럼을 추가하지 않고 기존 `clothing_items.image_url` 만 갱신한다(스키마 이원화 없음).

**Tech Stack:** Python 3.10+, uv, sqlite3, mflux(Z-Image-Turbo, 로컬 생성), boto3(R2 업로드), Pillow(WebP 변환), pytest(:memory: 픽스처), ruff.

## Global Constraints

- Python 3.10+, 패키지/실행은 **uv** (pip/poetry 아님). CLAUDE.md.
- **테스트되는 빌드 로직은 `src/playmcp_server/db/` 패키지 모듈**로, **mflux 가 필요한 배치 러너·업로더는 `scripts/`** 로 분리한다. (기존 규약: `build_items.py`·`build_item_colors.py` 는 db/ 에, `run_gen_batch.py`·`upload_images.py` 는 scripts/ 에.)
- 색 어휘는 **16색 `color_rules.NAMED_COLORS` 단일 출처**를 따른다. 새 한→영 매핑 `COLOR16_EN` 의 키 집합은 `NAMED_COLORS` 와 정확히 일치해야 하며 테스트로 강제한다.
- 이미지 키/파일명/URL 은 **단일 함수 `item_key()`** 로만 조립한다(문자열을 f-string 으로 흩뿌리지 않는다 — PR #17 리뷰의 "평면 키 규약이 f-string 안에만 존재" 회귀 방지).
- 모든 `open()` 에 `encoding="utf-8"` 명시(비-UTF-8 로케일에서 배치 중단 방지 — PR #17 리뷰 지적).
- 생성 시드는 재생성 가능하도록 `--seed-offset` 을 받는다(PR #17 §5 미해결 항목: 동일 재생성 시 시드 오프셋 필요).
- `.env` 의 `R2_ENDPOINT_URL/R2_ACCESS_KEY_ID/R2_SECRET_ACCESS_KEY/R2_BUCKET` 사용(커밋 금지, 이미 gitignore).
- `uv run ruff check .` · `uv run pytest` 통과.
- 서빙 DB 에 **새 컬럼을 만들지 않는다** — `clothing_items.image_url` UPDATE 만(스키마 단일 출처 유지).

## Prerequisites (착수 전 확보 — 코드 태스크 아님)

1. **생성 환경**: 서두현님의 mflux + Z-Image-Turbo 설치본. `run_gen_batch.py` 와 동일:
   `~/.local/share/uv/tools/mflux/bin/python` 에 `mflux` 가 있어야 한다. 셋업은 서두현님께 공유받는다.
2. **아이템 적재 clothing.db**: `clothing_items` 55,056건이 든 DB. `feat/clothing-items` 브랜치 이력에 있거나, 라벨 zip(이미 `~/Downloads/008.../Validation/02.라벨링데이터/` 에 다운로드됨)으로 재빌드:
   `uv run python -m playmcp_server.db.build_items <라벨디렉토리들> --dest /tmp/clothing.db`
3. **R2 자격증명**: `.env` 에 이미 채워짐(PR #13 에서 검증). `R2_BUCKET=tpo-clothing`.
4. **좌표 조율**: 서빙 DB(`scripts/build_serving_db.py`)는 서두현님 소유다. 이 플랜은 그 파일을 수정하지 않고, **그 뒤에 실행되는** 별도 단계로 `clothing_items.image_url` 을 갱신한다(Task 4). 병합 순서만 합의한다.

## File Structure

- **Create `src/playmcp_server/db/build_item_manifest.py`** — 색·의류 어휘 맵, `item_key()`, `item_prompt()`, `iter_manifest_rows()`, `build()`. clothing_items → 매니페스트 CSV. 순수·테스트 대상. (Task 1·2)
- **Create `src/playmcp_server/db/apply_item_images.py`** — 매니페스트/이미지 존재 여부로 서빙 DB 의 `clothing_items.image_url` 갱신. 테스트 대상. (Task 4)
- **Create `scripts/run_item_gen.py`** — mflux 배치 러너(제품샷). `run_gen_batch.py` 패턴 미러 + `--seed-offset`. 얇은 래퍼(dry-run 만 테스트). (Task 3)
- **Create `scripts/upload_item_images.py`** — R2 업로드(+WebP 변환). `upload_images.py` 의 boto3 클라이언트 패턴 재사용. (Task 5)
- **Modify `src/playmcp_server/tools/bottoms.py`** — 이미지 표시 시 "AI 생성 이미지" 고지 1줄(AI 기본법). (Task 6)
- **Create `tests/test_build_item_manifest.py`**, **`tests/test_apply_item_images.py`**; **Modify `tests/test_bottoms.py`**.

> **비-DRY 의도적 허용 1건**: `run_item_gen.py` 는 `scripts/run_gen_batch.py`(서두현님, main 병합·27h 배치 진행 중)와 구조가 겹친다. 진행 중인 배치를 깨지 않으려 공용 리팩터 대신 패턴 미러 + `--seed-offset` 개선본을 별도 파일로 둔다. **후속 트랙**: 두 배치 완료 후 `scripts/gen_lib.py` 로 통합.

---

### Task 1: 색·의류 어휘 + 제품샷 프롬프트 + 키 규약

**Files:**
- Create: `src/playmcp_server/db/build_item_manifest.py`
- Test: `tests/test_build_item_manifest.py`

**Interfaces:**
- Consumes: `playmcp_server.db.color_rules.NAMED_COLORS`(16색 frozenset, 동기화 강제용).
- Produces:
  - `COLOR16_EN: dict[str, str]` — 16색 한글 → 영어 색 단어.
  - `GARMENT_EN: dict[str, str]` — subcategory(영문) → 자연스러운 의류 명사.
  - `item_key(category: str, subcategory: str, color: str) -> str` — 안정 ASCII 키 `"{category}_{subcategory}_{color_en_slug}"`. `color` 가 `COLOR16_EN` 에 없으면 `KeyError`.
  - `item_prompt(category: str, subcategory: str, color: str) -> str` — Z-Image 제품샷 프롬프트(사람 없음).

- [ ] **Step 1: Write the failing test**

`tests/test_build_item_manifest.py`:
```python
"""clothing_items 제품샷 매니페스트 빌더 검증."""

import sqlite3

from playmcp_server.db import build_item_manifest as bim
from playmcp_server.db.color_rules import NAMED_COLORS


def test_color16_en_covers_exactly_named_colors() -> None:
    # 16색 단일 출처와 정확히 일치 (드리프트 방지 — 어휘 사본 회귀 가드)
    assert set(bim.COLOR16_EN) == set(NAMED_COLORS)


def test_item_key_is_ascii_and_stable() -> None:
    assert bim.item_key("bottom", "pants", "검정") == "bottom_pants_black"
    # 공백 있는 색 단어는 슬러그화
    assert bim.item_key("bottom", "skirt", "하늘색") == "bottom_skirt_sky-blue"


def test_item_prompt_mentions_color_and_garment_and_no_person() -> None:
    p = bim.item_prompt("bottom", "pants", "검정")
    assert "black" in p and "trousers" in p
    assert "no person" in p          # 사람 없음(제품샷)
    assert "white background" in p
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_build_item_manifest.py -q`
Expected: FAIL (`ModuleNotFoundError: playmcp_server.db.build_item_manifest`)

- [ ] **Step 3: Write minimal implementation**

`src/playmcp_server/db/build_item_manifest.py`:
```python
"""clothing_items → AI 제품샷 생성 매니페스트.

clothing_items 는 category/subcategory/color(16색)/gender 를 이미 갖고 있어
라벨 JSON 조인이 필요 없다. 제품샷은 (category, subcategory, color) 가 같으면
사실상 동일하므로 그 distinct 조합당 1장만 생성한다(수백 장). 각 clothing_items
행은 자기 조합의 대표 이미지를 가리킨다.
"""

from __future__ import annotations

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


def item_key(category: str, subcategory: str, color: str) -> str:
    """이미지 파일명·R2 키·URL 의 단일 출처. ASCII 안정 키."""
    color_slug = COLOR16_EN[color].replace(" ", "-")
    return f"{category}_{subcategory}_{color_slug}"


def item_prompt(category: str, subcategory: str, color: str) -> str:
    """사람 없는 제품 카탈로그 컷 프롬프트."""
    garment = GARMENT_EN.get(subcategory, subcategory)
    color_en = COLOR16_EN[color]
    return (
        f"product photograph of a single {color_en} {garment}, "
        "isolated on a plain white background, ghost mannequin invisible "
        "mannequin effect, centered, front view, no person, no model, "
        "no face, studio lighting, photorealistic, high detail fabric "
        "texture, e-commerce catalog style"
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_build_item_manifest.py -q`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add src/playmcp_server/db/build_item_manifest.py tests/test_build_item_manifest.py
git commit -m "feat(db): 제품샷 프롬프트·색/의류 어휘·item_key 규약"
```

---

### Task 2: clothing_items → distinct 매니페스트 CSV

**Files:**
- Modify: `src/playmcp_server/db/build_item_manifest.py`
- Test: `tests/test_build_item_manifest.py`

**Interfaces:**
- Consumes: `item_key`, `item_prompt`, `COLOR16_EN` (Task 1); `playmcp_server.db.schema.init_schema`.
- Produces:
  - `iter_manifest_rows(conn: sqlite3.Connection, category: str | None = None) -> list[dict]` — distinct (category, subcategory, color) 매니페스트 행. 각 행 키: `category, subcategory, color, seed, filename, prompt`. `color` 는 한글 16색(서빙 매칭용), `filename = f"items/{item_key(...)}.png"`, `seed = sha256(item_key)[:8]`.
  - `build(conn: sqlite3.Connection, out_csv: Path, category: str | None = None) -> int` — CSV 기록, 행 수 반환.

- [ ] **Step 1: Write the failing test**

`tests/test_build_item_manifest.py` 에 추가:
```python
import csv
import hashlib

import pytest

from playmcp_server.db import schema

_ICOLS = "id,name,category,gender,color,subcategory,deleted_at"


@pytest.fixture
def items_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?)",
        [
            # 같은 (category,subcategory,color) 조합 2건 → 1행으로 접혀야 함
            ("b1", "n", "bottom", "여성", "검정", "pants", None),
            ("b2", "n", "bottom", "남성", "검정", "pants", None),
            ("b3", "n", "bottom", "여성", "파랑", "skirt", None),
            ("t1", "n", "top", "여성", "흰색", "blouse", None),
            # color NULL → 제외
            ("x1", "n", "bottom", "여성", None, "pants", None),
            # soft-deleted → 제외
            ("d1", "n", "bottom", "여성", "빨강", "pants", "2026-07-04"),
        ],
    )
    conn.commit()
    return conn


def test_iter_rows_dedups_by_combo(items_conn) -> None:
    rows = bim.iter_manifest_rows(items_conn)
    keys = {r["filename"] for r in rows}
    # 검정 pants 는 2건→1행, 파랑 skirt, 흰색 blouse → 총 3행. NULL·삭제 제외.
    assert len(rows) == 3
    assert "items/bottom_pants_black.png" in keys
    assert "items/bottom_skirt_blue.png" in keys
    assert "items/top_blouse_white.png" in keys


def test_iter_rows_category_filter(items_conn) -> None:
    rows = bim.iter_manifest_rows(items_conn, category="bottom")
    assert {r["subcategory"] for r in rows} == {"pants", "skirt"}
    assert all(r["category"] == "bottom" for r in rows)


def test_iter_rows_seed_is_stable_hash(items_conn) -> None:
    row = next(r for r in bim.iter_manifest_rows(items_conn)
               if r["filename"] == "items/bottom_pants_black.png")
    expected = int(hashlib.sha256(b"bottom_pants_black").hexdigest()[:8], 16)
    assert row["seed"] == expected


def test_build_writes_csv(items_conn, tmp_path) -> None:
    out = tmp_path / "items_manifest.csv"
    n = bim.build(items_conn, out, category="bottom")
    assert n == 2
    with open(out, encoding="utf-8", newline="") as f:
        got = list(csv.DictReader(f))
    assert {r["prompt"] for r in got}  # 프롬프트 채워짐
    assert all(r["color"] in ("검정", "파랑") for r in got)  # 한글 16색 보존
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_build_item_manifest.py -q`
Expected: FAIL (`AttributeError: module ... has no attribute 'iter_manifest_rows'`)

- [ ] **Step 3: Write minimal implementation**

`build_item_manifest.py` 상단 import 및 하단에 추가:
```python
import argparse
import csv
import hashlib
import logging
import sqlite3
import sys
from pathlib import Path

logger = logging.getLogger("playmcp_server.db.build_item_manifest")
_DATA = Path(__file__).resolve().parent.parent / "data"

_MANIFEST_COLS = ("category", "subcategory", "color", "seed", "filename", "prompt")


def iter_manifest_rows(
    conn: sqlite3.Connection, category: str | None = None
) -> list[dict]:
    """distinct (category, subcategory, color) → 매니페스트 행 목록."""
    where = ["color IS NOT NULL", "subcategory IS NOT NULL", "deleted_at IS NULL"]
    params: list[object] = []
    if category:
        where.append("category = ?")
        params.append(category)
    sql = (
        "SELECT DISTINCT category, subcategory, color FROM clothing_items "
        "WHERE " + " AND ".join(where) + " ORDER BY category, subcategory, color"
    )
    out: list[dict] = []
    for cat, sub, color in conn.execute(sql, params):
        if color not in COLOR16_EN:  # 방어: 미매핑 색(예 'Mixed') 스킵
            continue
        key = item_key(cat, sub, color)
        out.append({
            "category": cat,
            "subcategory": sub,
            "color": color,  # 한글 16색 — 서빙 시 clothing_items.color 와 매칭
            "seed": int(hashlib.sha256(key.encode()).hexdigest()[:8], 16),
            "filename": f"items/{key}.png",
            "prompt": item_prompt(cat, sub, color),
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_build_item_manifest.py -q`
Expected: PASS (7 passed)

- [ ] **Step 5: Commit**

```bash
git add src/playmcp_server/db/build_item_manifest.py tests/test_build_item_manifest.py
git commit -m "feat(db): clothing_items → distinct 제품샷 매니페스트 CSV"
```

---

### Task 3: mflux 제품샷 배치 러너 (scripts/)

**Files:**
- Create: `scripts/run_item_gen.py`
- Test: `tests/test_run_item_gen.py` (dry-run 만 — mflux 미탑재 환경에서 검증 가능)

**Interfaces:**
- Consumes: Task 2 매니페스트 CSV(`seed, filename, prompt` 컬럼).
- Produces: `<outdir>/items/<key>.png` 파일들. `--seed-offset N` 은 실효 시드를 `seed + N` 으로 바꿔 재생성 시 다른 이미지를 얻게 한다(PR #17 §5 해결).

- [ ] **Step 1: Write the failing test**

`tests/test_run_item_gen.py`:
```python
"""제품샷 배치 러너 — dry-run(모델 미로드) 검증."""

import csv
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_item_gen.py"


def _manifest(tmp_path):
    p = tmp_path / "m.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "subcategory", "color", "seed", "filename", "prompt"])
        w.writerow(["bottom", "pants", "검정", "123", "items/bottom_pants_black.png",
                    "product photograph of a single black trousers"])
    return p


def test_dry_run_lists_without_generating(tmp_path) -> None:
    out = tmp_path / "imgs"
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--manifest", str(_manifest(tmp_path)),
         "--outdir", str(out), "--dry-run"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0
    assert "bottom_pants_black" in (r.stdout + r.stderr)
    # dry-run 은 파일을 만들지 않는다
    assert not (out / "items" / "bottom_pants_black.png").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_run_item_gen.py -q`
Expected: FAIL (`FileNotFoundError` / returncode != 0 — 스크립트 없음)

- [ ] **Step 3: Write minimal implementation**

`scripts/run_item_gen.py`:
```python
"""매니페스트 기반 제품샷 배치 생성 — 재개 안전(있는 파일 스킵).

mflux 의 Z-Image-Turbo 를 1회 로드해 매니페스트의 프롬프트를 순회 생성한다.
mflux 설치 파이썬으로 실행:

  caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
      scripts/run_item_gen.py --manifest .../items_manifest.csv --outdir .../Ai-item

--seed-offset 로 불량 재생성 시 다른 이미지를 얻는다(동일 시드 재생성 회피).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time

NEGATIVE = (
    "person, human, model, face, hands, mannequin head, text, watermark, "
    "logo, multiple items, collage, split image, photo frame, film border"
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=768)  # 제품샷 정사각
    ap.add_argument("--steps", type=int, default=9)
    ap.add_argument("--seed-offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="모델 없이 대상만 출력")
    args = ap.parse_args()

    with open(args.manifest, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    os.makedirs(args.outdir, exist_ok=True)
    todo = [
        r for r in rows
        if not os.path.exists(os.path.join(args.outdir, r["filename"]))
    ]
    if args.limit:
        todo = todo[: args.limit]
    print(f"전체 {len(rows)}행 / 남은 {len(todo)}행", flush=True)

    if args.dry_run:
        for r in todo:
            print(f"[dry-run] {r['filename']}", flush=True)
        return
    if not todo:
        return

    from mflux.models.common.config import ModelConfig
    from mflux.models.z_image.variants.z_image import ZImage

    model = ZImage(model_config=ModelConfig.z_image_turbo())
    fail_log = os.path.join(args.outdir, "failures.log")
    t0 = time.time()
    done = 0
    for r in todo:
        out = os.path.join(args.outdir, r["filename"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            image = model.generate_image(
                seed=int(r["seed"]) + args.seed_offset,
                prompt=r["prompt"],
                width=args.width,
                height=args.height,
                num_inference_steps=args.steps,
                negative_prompt=NEGATIVE,
            )
            image.save(path=out, export_json_metadata=False)
            done += 1
            elapsed = time.time() - t0
            eta = elapsed / done * (len(todo) - done) / 3600
            print(f"[{done}/{len(todo)}] {r['filename']} "
                  f"({elapsed / done:.0f}s/장, 남은 {eta:.1f}h)", flush=True)
        except KeyboardInterrupt:
            print("중단됨 — 재실행하면 이어서 생성.", flush=True)
            sys.exit(1)
        except Exception as e:  # noqa: BLE001
            with open(fail_log, "a", encoding="utf-8") as lf:
                lf.write(f"{r['filename']}\t{type(e).__name__}: {e}\n")
            print(f"실패 {r['filename']}: {e}", flush=True)
    print(f"완료 {done}장, {(time.time() - t0) / 3600:.1f}h", flush=True)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_run_item_gen.py -q`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add scripts/run_item_gen.py tests/test_run_item_gen.py
git commit -m "feat(scripts): 제품샷 mflux 배치 러너 (재개 안전 + seed-offset)"
```

---

### Task 4: 서빙 DB 의 clothing_items.image_url 갱신

**Files:**
- Create: `src/playmcp_server/db/apply_item_images.py`
- Test: `tests/test_apply_item_images.py`

**Interfaces:**
- Consumes: `build_item_manifest.item_key` (Task 1); `clothing_items` 테이블.
- Produces: `apply(conn, images_dir: Path, url_base: str) -> int` — 각 활성 `clothing_items` 행의 (category, subcategory, color) 로 `item_key` 를 구해, `<images_dir>/items/<key>.png` 가 존재하면 `image_url = "{url_base}/items/{key}.png"` 로 UPDATE. 갱신 행 수 반환. 이미지 없는 행은 손대지 않는다(기존 객체 키 유지 → `recommend_bottoms` 의 `http` 가드로 미표시).

- [ ] **Step 1: Write the failing test**

`tests/test_apply_item_images.py`:
```python
"""서빙 DB 의 clothing_items.image_url 을 생성 이미지 URL 로 갱신."""

import sqlite3

import pytest

from playmcp_server.db import apply_item_images, schema

_ICOLS = "id,name,category,gender,color,subcategory,image_url,deleted_at"


@pytest.fixture
def conn() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    schema.init_schema(c)
    c.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?,?)",
        [
            ("b1", "n", "bottom", "여성", "검정", "pants", "b1.jpg", None),
            ("b2", "n", "bottom", "남성", "검정", "pants", "b2.jpg", None),  # 같은 조합
            ("b3", "n", "bottom", "여성", "파랑", "skirt", "b3.jpg", None),  # 이미지 없음
        ],
    )
    c.commit()
    return c


def test_apply_updates_only_present_combos(conn, tmp_path) -> None:
    # 검정 pants 이미지만 존재
    items = tmp_path / "items"
    items.mkdir()
    (items / "bottom_pants_black.png").write_bytes(b"x")

    n = apply_item_images.apply(conn, tmp_path, "https://cdn.example")
    assert n == 2  # b1, b2 (같은 조합)

    urls = dict(conn.execute("SELECT id, image_url FROM clothing_items"))
    assert urls["b1"] == "https://cdn.example/items/bottom_pants_black.png"
    assert urls["b2"] == "https://cdn.example/items/bottom_pants_black.png"
    assert urls["b3"] == "b3.jpg"  # 이미지 없음 → 원본 키 유지
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_apply_item_images.py -q`
Expected: FAIL (`ModuleNotFoundError: playmcp_server.db.apply_item_images`)

- [ ] **Step 3: Write minimal implementation**

`src/playmcp_server/db/apply_item_images.py`:
```python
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


def apply(conn: sqlite3.Connection, images_dir: Path, url_base: str) -> int:
    """이미지가 존재하는 조합의 clothing_items.image_url 을 공개 URL 로 UPDATE."""
    images_dir = Path(images_dir)
    base = url_base.rstrip("/")
    rows = conn.execute(
        "SELECT id, category, subcategory, color FROM clothing_items "
        "WHERE color IS NOT NULL AND subcategory IS NOT NULL "
        "AND deleted_at IS NULL"
    ).fetchall()
    updated = 0
    for oid, cat, sub, color in rows:
        if color not in COLOR16_EN:
            continue
        key = item_key(cat, sub, color)
        if (images_dir / "items" / f"{key}.png").exists():
            conn.execute(
                "UPDATE clothing_items SET image_url = ? WHERE id = ?",
                (f"{base}/items/{key}.png", oid),
            )
            updated += 1
    conn.commit()
    return updated


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="서빙 DB 에 제품샷 URL 반영")
    ap.add_argument("--db", required=True, help="서빙 clothing.db (build_serving_db 산출물)")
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_apply_item_images.py -q`
Expected: PASS (1 passed)

- [ ] **Step 5: Commit**

```bash
git add src/playmcp_server/db/apply_item_images.py tests/test_apply_item_images.py
git commit -m "feat(db): 제품샷 이미지를 서빙 DB clothing_items.image_url 에 반영"
```

---

### Task 5: R2 업로드(+WebP 변환)

**Files:**
- Create: `scripts/upload_item_images.py`
- Test: `tests/test_upload_item_images.py` (WebP 변환 + 키 규약 순수 로직만; 네트워크 제외)

**Interfaces:**
- Consumes: `<outdir>/items/*.png`; `.env` R2 자격증명; `scripts/upload_images.py` 의 boto3 클라이언트 패턴.
- Produces: R2 객체 `items/<key>.webp`(기본) 또는 `.png`. `--dry-run` 은 업로드 없이 대상·크기 출력. 순수 함수 `to_webp(png_bytes: bytes, quality: int = 82) -> bytes`.

> PR #17 리뷰: PNG 서빙은 장당 1~2MB. 제품샷은 WebP q82 로 ~90% 절감. 업로드 스텝이 아직 없으니 지금 WebP 로 시작한다. 서빙 URL 은 Task 4 에서 `.png` 로 조립하므로, **WebP 업로드 시 Task 4 의 확장자도 `.webp` 로 맞춘다**(둘의 단일 출처: `item_key` + 확장자 상수).

- [ ] **Step 1: Write the failing test**

`tests/test_upload_item_images.py`:
```python
"""제품샷 업로더 — WebP 변환 순수 로직."""

import io

from PIL import Image

from scripts import upload_item_images as u


def test_to_webp_shrinks_and_is_valid() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (768, 768), (10, 20, 30)).save(buf, "PNG")
    png = buf.getvalue()
    webp = u.to_webp(png, quality=82)
    assert Image.open(io.BytesIO(webp)).format == "WEBP"
    assert len(webp) < len(png)  # 단색이라도 WebP 가 작다
```

> 참고: `scripts/` 를 import 하려면 `tests/conftest.py` 에 경로 추가가 필요하다. 아래 Step 3 에서 함께 처리.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_upload_item_images.py -q`
Expected: FAIL (`ModuleNotFoundError: scripts` 또는 `upload_item_images`)

- [ ] **Step 3: Write minimal implementation**

`tests/conftest.py` 끝에 추가(scripts import 가능하게):
```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

`scripts/upload_item_images.py`:
```python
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
```

Task 4 확장자 정합: `apply_item_images.apply` 의 존재 확인·URL 을 `.webp` 로 바꾼다(`f"{key}.png"` → 상수 `_EXT = ".webp"` 도입, 존재 확인은 로컬 `.png`, URL 은 `.webp`). 이 변경과 Task 4 테스트 갱신(`bottom_pants_black.webp` 기대)을 이 커밋에 포함한다.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_upload_item_images.py tests/test_apply_item_images.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/upload_item_images.py tests/test_upload_item_images.py tests/conftest.py \
        src/playmcp_server/db/apply_item_images.py tests/test_apply_item_images.py
git commit -m "feat(scripts): 제품샷 R2 업로드 + WebP 변환, 서빙 URL .webp 정합"
```

---

### Task 6: recommend_bottoms 에 "AI 생성 이미지" 고지 (AI 기본법)

**Files:**
- Modify: `src/playmcp_server/tools/bottoms.py`
- Test: `tests/test_bottoms.py`

**Interfaces:**
- Consumes: 없음(표시 문자열만).
- Produces: 이미지가 하나라도 렌더될 때 결과 말미에 `> AI 생성 이미지입니다.` 1줄 추가.

- [ ] **Step 1: Write the failing test**

`tests/test_bottoms.py` 에 추가:
```python
@pytest.mark.asyncio
async def test_recommend_shows_ai_image_disclosure(tmp_path, monkeypatch,
                                                    client_session) -> None:
    # http image_url 이 있는 하의 → 이미지 렌더 → 고지문 노출
    db = tmp_path / "items.db"
    _seed(db, [
        ("bk", "n", "bottom", "남성", "검정", "팬츠", None),
    ])
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE clothing_items SET image_url='https://cdn/items/bottom_팬츠_black.webp'"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    try:
        async with client_session() as client:
            res = await client.call_tool("recommend_bottoms", {"top_color": "파랑"})
        text = res.content[0].text
        assert "![하의]" in text            # 이미지 렌더됨
        assert "AI 생성 이미지" in text      # 고지문
    finally:
        repository.reset_repository()
```

> `_seed` 는 test_bottoms.py 에 이미 있는 헬퍼(현재 시그니처는 컬럼 7개). image_url 을 seed 후 UPDATE 로 넣는다.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_bottoms.py -k disclosure -q`
Expected: FAIL (고지문 없음)

- [ ] **Step 3: Write minimal implementation**

`src/playmcp_server/tools/bottoms.py` — 결과 조립부에서 이미지 표시 여부를 추적해 말미에 고지:
```python
        head = f"**{top_color}** 상의에 어울리는 하의 추천"
        lines = [head, ""]
        shown_image = False
        for i, it in enumerate(items, 1):
            kind = _HTYPE_KR.get(htype.get(it.color or "", ""), "")
            sub = it.subcategory or "하의"
            tag = f" ({kind})" if kind else ""
            line = f"{i}. {it.color} {sub}{tag}"
            if it.image_url and it.image_url.startswith("http"):
                line += f"\n   ![하의]({it.image_url})"
                shown_image = True
            lines.append(line)
        if shown_image:
            lines += ["", "> AI 생성 이미지입니다."]
        return "\n".join(lines)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_bottoms.py -q`
Expected: PASS (기존 + 신규 통과)

- [ ] **Step 5: Commit**

```bash
git add src/playmcp_server/tools/bottoms.py tests/test_bottoms.py
git commit -m "feat(tools): recommend_bottoms 이미지에 AI 생성 고지 (AI 기본법)"
```

---

## 파이프라인 실행 순서 (구현 완료 후, 로컬)

```bash
# 1) 매니페스트 (bottom 먼저 — recommend_bottoms 소비 대상, ~수십 장)
uv run python -m playmcp_server.db.build_item_manifest \
    --db /tmp/clothing.db --out /tmp/Ai-item/items_manifest.csv --category bottom
# 2) 생성 (mflux 환경)
caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
    scripts/run_item_gen.py --manifest /tmp/Ai-item/items_manifest.csv --outdir /tmp/Ai-item
# 3) 업로드
uv run --extra upload python scripts/upload_item_images.py --images-dir /tmp/Ai-item
# 4) 서두현님 build_serving_db.py 산출물에 반영
uv run python -m playmcp_server.db.apply_item_images \
    --db /tmp/clothing_serving.db --images-dir /tmp/Ai-item
```
검증: `CLOTHING_DB_PATH=/tmp/clothing_serving.db` 로 `recommend_bottoms("파랑")` 호출 → 이미지 + 고지문.

---

## Self-Review

**Spec coverage** (design doc §5 "clothing_items 용 제품샷 파이프라인" + 채팅에서 jamin 이 맡은 범위):
- 제품샷 프롬프트(사람 없음) → Task 1 ✅ / 매니페스트 → Task 2 ✅ / 배치 생성 → Task 3 ✅ / R2 업로드 → Task 5 ✅ / 서빙 반영 → Task 4 ✅ / AI 생성 고지(§5) → Task 6 ✅.
- 범위 밖(명시): 서두현님 소유 `build_serving_db.py` 수정(Task 4 는 그 뒤 별도 단계로 회피), tops/outer/dress 다른 도구용 이미지(빌더는 `--category` 로 지원하나 MVP 는 bottom), 두 러너 통합 리팩터(후속).

**PR #17 리뷰 회귀 반영**: seed-offset(Task 3) ✅ / encoding=utf-8 전 open() ✅ / 키 규약 단일 함수 item_key ✅ / WebP(Task 5) ✅ / 스키마 이원화 회피(image_url UPDATE only) ✅ / url_base rstrip(Task 4) ✅.

**Placeholder scan**: 모든 구현 스텝에 실제 코드·테스트·명령·기대출력 포함. TBD 없음.

**Type consistency**: `item_key(category, subcategory, color)` 시그니처가 Task 1 정의 = Task 2·4 사용과 일치. 매니페스트 컬럼 `_MANIFEST_COLS`(category, subcategory, color, seed, filename, prompt)가 Task 2 생성 = Task 3 소비와 일치. `COLOR16_EN` 키 = `NAMED_COLORS`(테스트 강제). 확장자 `.webp` 는 Task 5 에서 Task 4 와 정합.
