# season_fit 사전계산 + 1군 우선 샘플링 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 계절 적합 판정을 빌드타임 컬럼(0/1/2)으로 이전하고, 라벨이 완전한 코디(1군)를 우선 추천한다.

**Architecture:** 새 모듈 `db/season_fit.py` 가 규칙의 단일 소스(행 단위 순수 함수). `build_db`(미래 빌드)와 새 CLI `db/derive_fit.py`(동봉 DB 파생)가 이를 공유한다. `repository.sample_outfits` 는 `season_where` SQL 조각 대신 `{fit} >= 1` 필터 + 1군 우선 정렬을 쓰고, `season.py` 의 `season_where` 는 삭제한다. 계절 규칙 자체는 PR #12·#14 그대로 — 위치만 이동한다.

**Tech Stack:** Python 3.10+, uv, SQLite, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-07-02-season-fit-design.md`

## Global Constraints

- 패키지/실행 관리는 **uv**: 테스트 `uv run pytest`, 린트 `uv run ruff check .`
- stdio transport 에서 stdout(print) 금지 — src/ 로그는 stderr/logging 만
- 주석·docstring 은 한국어, 한 줄 88자 이내(ruff 기본)
- fit 값 의미는 전 태스크 공통: **0 부적합 / 1 적합·1군(존재 부위의 판정
  라벨 완전) / 2 적합·2군(결측 통과)**. NULL = 미파생(필터 `>= 1` 에서 배제)
- 부위 부재(category NULL)와 라벨 결측은 구분 불가 — **존재 부위만 검사**
- 커밋은 태스크마다 1회, 메시지는 각 태스크 Step 에 명시된 것 사용

---

### Task 1: 규칙 모듈 `db/season_fit.py`

**Files:**
- Create: `src/playmcp_server/db/season_fit.py`
- Test: `tests/test_season_fit.py` (신규)

**Interfaces:**
- Consumes: 없음 (순수 함수 — DB·다른 모듈 의존 없음)
- Produces: `SEASON_FIT_COLS: dict[str, str]` (`{"여름": "summer_fit", "겨울": "winter_fit", "봄가을": "springfall_fit"}`), `summer_fit(row) -> int`, `winter_fit(row) -> int`, `springfall_fit(row) -> int` — row 는 dict 또는 `sqlite3.Row`. Task 2·3·4 가 import 한다.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season_fit.py` 를 생성:

```python
"""season_fit 순수 함수 — 계절 적합(0/1/2) 판정 검증."""

import sqlite3

from playmcp_server.db.season_fit import (
    SEASON_FIT_COLS,
    springfall_fit,
    summer_fit,
    winter_fit,
)


def test_fit_cols_cover_all_seasons() -> None:
    from playmcp_server.db.season import SEASONS

    assert set(SEASON_FIT_COLS) == SEASONS
    assert set(SEASON_FIT_COLS.values()) == {
        "summer_fit", "winter_fit", "springfall_fit"
    }


def test_summer_exclusions() -> None:
    # PR #12 규칙: 따뜻·아우터 전면·맥시·긴팔·니트/후드 제외
    assert summer_fit({"top_warmth": "따뜻"}) == 0
    assert summer_fit({"bottom_warmth": "따뜻"}) == 0
    assert summer_fit({"outer_category": "가디건"}) == 0
    assert summer_fit({"outer_category": "코트"}) == 0
    assert summer_fit({"bottom_length": "맥시"}) == 0
    assert summer_fit({"dress_length": "맥시"}) == 0
    assert summer_fit({"top_sleeve": "긴팔"}) == 0
    assert summer_fit({"dress_sleeve": "긴팔"}) == 0
    assert summer_fit({"top_category": "니트웨어"}) == 0
    assert summer_fit({"top_category": "후드티"}) == 0


def test_summer_tiers() -> None:
    # 존재 부위의 판정 라벨(§4.1 표)이 완전하면 1군, 하나라도 결측이면 2군
    assert summer_fit({"top_category": "티셔츠", "top_sleeve": "반팔",
                       "top_warmth": "시원"}) == 1
    assert summer_fit({"top_category": "티셔츠", "top_sleeve": "반팔"}) == 2
    assert summer_fit({"top_category": "티셔츠", "top_sleeve": "7부소매",
                       "top_warmth": "중립"}) == 1      # 7부 허용
    assert summer_fit({"bottom_category": "팬츠", "bottom_warmth": "중립",
                       "bottom_length": "발목"}) == 1
    assert summer_fit({"bottom_category": "팬츠"}) == 2
    assert summer_fit({}) == 1  # 부위 없음 → 검사 대상 없음 (실 DB 는 완성 필터가 거름)


def test_winter_exclusions_and_inclusion() -> None:
    # PR #14 규칙: 배제형 + 포함형(아우터 OR 보온 상의·원피스)
    assert winter_fit({"top_warmth": "시원", "outer_category": "코트"}) == 0
    assert winter_fit({"top_sleeve": "반팔", "outer_category": "코트"}) == 0
    assert winter_fit({"dress_length": "미니", "outer_category": "코트"}) == 0
    assert winter_fit({"bottom_length": "미디", "outer_category": "코트"}) == 0
    assert winter_fit({"top_category": "브라탑", "outer_category": "코트"}) == 0
    # 포함형: 양성 근거 없으면 제외 ("얇은 상의 한 장", 전부 결측)
    assert winter_fit({"top_category": "티셔츠", "top_sleeve": "긴팔",
                       "top_warmth": "중립"}) == 0
    assert winter_fit({}) == 0


def test_winter_tiers() -> None:
    assert winter_fit({"outer_category": "코트", "outer_sleeve": "긴팔",
                       "outer_warmth": "따뜻"}) == 1
    assert winter_fit({"outer_category": "코트"}) == 2       # 아우터 라벨 결측
    assert winter_fit({"top_category": "니트웨어", "top_sleeve": "긴팔",
                       "top_warmth": "따뜻"}) == 1
    assert winter_fit({"top_category": "니트웨어"}) == 2
    assert winter_fit({"dress_category": "드레스", "dress_sleeve": "긴팔",
                       "dress_warmth": "따뜻", "dress_length": "롱"}) == 1
    # 맥시 하의는 겨울 허용, 아우터 라벨 결측이라 2군
    assert winter_fit({"bottom_length": "맥시", "outer_category": "코트"}) == 2


def test_springfall_exclusions() -> None:
    assert springfall_fit({"outer_category": "패딩"}) == 0
    assert springfall_fit({"outer_category": "코트",
                           "outer_material": "퍼"}) == 0
    assert springfall_fit({"outer_category": "점퍼",
                           "outer_material": "무스탕"}) == 0
    assert springfall_fit({"outer_category": "코트",
                           "outer_material": "벨벳,퍼"}) == 0  # 다중값


def test_springfall_tiers() -> None:
    assert springfall_fit({"outer_category": "코트",
                           "outer_material": "울/캐시미어"}) == 1
    assert springfall_fit({"outer_category": "코트"}) == 2    # 소재 결측
    assert springfall_fit({"top_category": "티셔츠"}) == 1    # 아우터 없음


def test_accepts_sqlite_row() -> None:
    # sqlite3.Row 는 .get 이 없다 — 누락 키를 None 취급하는지 검증
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE t (top_category TEXT, top_sleeve TEXT, top_warmth TEXT)"
    )
    conn.execute("INSERT INTO t VALUES ('티셔츠','반팔','시원')")
    row = conn.execute("SELECT * FROM t").fetchone()
    assert summer_fit(row) == 1
    conn.close()
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season_fit.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'playmcp_server.db.season_fit'`

- [ ] **Step 3: 구현**

`src/playmcp_server/db/season_fit.py` 를 생성:

```python
"""계절 적합(fit) 판정 — 빌드타임 사전계산의 단일 규칙 소스.

한 행(dict 또는 sqlite3.Row) → 계절별 적합값 0/1/2:
  0 = 부적합, 1 = 적합·1군(존재 부위의 판정 라벨 완전),
  2 = 적합·2군(결측 라벨 덕 통과 — 샘플링 후순위).
규칙 내용은 여름/겨울·봄가을 신뢰성 설계(docs/superpowers/specs/)와 동일.
부위 부재(category NULL)와 라벨 결측은 구분 불가 — 존재 부위만 검사한다.
build_db(미래 빌드)와 derive_fit(기존 DB 파생)가 공유한다.
"""

from __future__ import annotations

# 계절 → outfits 의 fit 컬럼명. repository 필터·derive·build 공용.
SEASON_FIT_COLS: dict[str, str] = {
    "여름": "summer_fit",
    "겨울": "winter_fit",
    "봄가을": "springfall_fit",
}


def _g(row, key: str):
    """dict/sqlite3.Row 공용 접근 — 누락 키는 None."""
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


# 계절별 판정 관련 라벨 — 존재 부위(category 有)만 검사 (설계 §4.1 표).
_SUMMER_LABELS: dict[str, tuple[str, ...]] = {
    "top": ("top_sleeve", "top_warmth"),
    "bottom": ("bottom_warmth", "bottom_length"),
    "dress": ("dress_sleeve", "dress_warmth", "dress_length"),
}
_WINTER_LABELS: dict[str, tuple[str, ...]] = {
    "top": ("top_sleeve", "top_warmth"),
    "bottom": ("bottom_warmth", "bottom_length"),
    "outer": ("outer_sleeve", "outer_warmth"),
    "dress": ("dress_sleeve", "dress_warmth", "dress_length"),
}
_SPRINGFALL_LABELS: dict[str, tuple[str, ...]] = {
    "outer": ("outer_material",),
}


def _tier(row, labels: dict[str, tuple[str, ...]]) -> int:
    """적합 판정된 행의 1군/2군: 존재 부위의 관련 라벨이 결측이면 2군."""
    for part, cols in labels.items():
        if _g(row, f"{part}_category") is None:
            continue
        if any(_g(row, c) is None for c in cols):
            return 2
    return 1


def summer_fit(row) -> int:
    """여름: 따뜻·아우터 전면·맥시·긴팔·니트/후드 제외 (배제형, NULL 통과)."""
    if _g(row, "outer_category") is not None:
        return 0
    for c in ("top_warmth", "bottom_warmth", "dress_warmth"):
        if _g(row, c) == "따뜻":
            return 0
    if _g(row, "bottom_length") == "맥시" or _g(row, "dress_length") == "맥시":
        return 0
    if _g(row, "top_sleeve") == "긴팔" or _g(row, "dress_sleeve") == "긴팔":
        return 0
    if _g(row, "top_category") in ("니트웨어", "후드티"):
        return 0
    return _tier(row, _SUMMER_LABELS)


def winter_fit(row) -> int:
    """겨울: 배제형(시원·민소매류·미니류·브라탑) + 포함형(양성 근거 요구)."""
    for c in ("top_warmth", "bottom_warmth", "outer_warmth", "dress_warmth"):
        if _g(row, c) == "시원":
            return 0
    for c in ("top_sleeve", "outer_sleeve", "dress_sleeve"):
        if _g(row, c) in ("민소매", "반팔", "캡"):
            return 0
    if _g(row, "bottom_length") in ("미니", "미디", "니렝스"):
        return 0
    if _g(row, "dress_length") in ("미니", "미디", "니렝스"):
        return 0
    if _g(row, "top_category") == "브라탑":
        return 0
    warm = (
        _g(row, "outer_category") is not None
        or _g(row, "top_warmth") == "따뜻"
        or _g(row, "top_category") in ("니트웨어", "후드티")
        or _g(row, "dress_warmth") == "따뜻"
    )
    if not warm:
        return 0
    return _tier(row, _WINTER_LABELS)


def springfall_fit(row) -> int:
    """봄가을: 패딩·퍼/무스탕 아우터 제외 (소재는 쉼표 결합 다중값)."""
    if _g(row, "outer_category") == "패딩":
        return 0
    mat = _g(row, "outer_material")
    if mat is not None and ("퍼" in mat or "무스탕" in mat):
        return 0
    return _tier(row, _SPRINGFALL_LABELS)
```

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season_fit.py -v && uv run pytest && uv run ruff check .`
Expected: 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season_fit.py tests/test_season_fit.py
git commit -m "feat: season_fit 규칙 모듈 — 계절 적합 0/1/2 순수 함수"
```

---

### Task 2: 스키마 fit 컬럼·인덱스 + build_db 통합

**Files:**
- Modify: `src/playmcp_server/db/schema.py`
- Modify: `src/playmcp_server/db/build_db.py`
- Test: `tests/test_schema.py`, `tests/test_build_db.py`

**Interfaces:**
- Consumes: Task 1 의 `summer_fit`/`winter_fit`/`springfall_fit`
- Produces: `init_schema` 가 fit 3컬럼 + `idx_outfits_{summer,winter,springfall}_fit` 인덱스를 생성. `parse_outfit` 반환 dict 에 fit 3키 포함, `build()` 가 DB 에 적재.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_schema.py` 끝에 추가:

```python
def test_schema_has_fit_columns_and_indexes() -> None:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    cols = {r[1]: r[2] for r in conn.execute("PRAGMA table_info(outfits)")}
    for c in ("summer_fit", "winter_fit", "springfall_fit"):
        assert cols.get(c) == "INTEGER", f"컬럼 누락/타입 오류: {c}"
    idx = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
    }
    for c in ("summer_fit", "winter_fit", "springfall_fit"):
        assert f"idx_outfits_{c}" in idx, f"인덱스 누락: idx_outfits_{c}"
```

`tests/test_build_db.py` 끝에 추가:

```python
def test_parse_computes_season_fit() -> None:
    # 반팔+린넨 상의, 하의는 소재 미지정(보온 결측) → 여름 2군
    row = build_db.parse_outfit(
        _doc(30, top_sleeve="반팔", top_material=["린넨"]), now="t"
    )
    assert row["summer_fit"] == 2       # 하의 보온 결측 → 2군
    assert row["winter_fit"] == 0       # 반팔 → 겨울 부적합
    assert row["springfall_fit"] == 1   # 아우터 없음 → 1군


def test_parse_summer_fit_tier1_when_labels_complete() -> None:
    row = build_db.parse_outfit(
        _doc(31, top_sleeve="반팔", top_material=["린넨"],
             bottom_material=["데님"]), now="t"
    )
    assert row["summer_fit"] == 1


def test_build_persists_fit_columns(tmp_path) -> None:
    root = tmp_path / "labels"
    _write(root, "모던", 1, top_sleeve="반팔", top_material=["린넨"],
           bottom_material=["데님"])
    dest = tmp_path / "out.db"
    build_db.build(root, dest, url_base="https://b")
    conn = sqlite3.connect(dest)
    r = conn.execute(
        "SELECT summer_fit, winter_fit, springfall_fit FROM outfits"
    ).fetchone()
    assert r == (1, 0, 1)
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_schema.py tests/test_build_db.py -v`
Expected: 신규 4개 FAIL (컬럼 없음 / row 에 fit 키 없음)

- [ ] **Step 3: 구현**

(1) `src/playmcp_server/db/schema.py` 의 `SCHEMA` 에서 `is_complete` 줄 뒤에 컬럼을, 인덱스 블록 끝에 인덱스를 추가:

```sql
    is_complete INTEGER,            -- 완성 코디 여부(원피스 or 상의+하의)

    -- 계절 적합(파생): 0 부적합 / 1 적합·1군 / 2 적합·2군. NULL = 미파생.
    -- 규칙·값 의미: db/season_fit.py
    summer_fit     INTEGER,
    winter_fit     INTEGER,
    springfall_fit INTEGER,
```

```sql
CREATE INDEX IF NOT EXISTS idx_outfits_summer_fit
  ON outfits(style, summer_fit) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outfits_winter_fit
  ON outfits(style, winter_fit) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outfits_springfall_fit
  ON outfits(style, springfall_fit) WHERE deleted_at IS NULL;
```

(2) `src/playmcp_server/db/build_db.py`:

- import 블록의 `from playmcp_server.db import schema` 를
  `from playmcp_server.db import schema, season_fit` 으로 변경.
- `_INSERT` 의 `"is_complete,"` 를
  `"is_complete,summer_fit,winter_fit,springfall_fit,"` 으로,
  `":is_complete,"` 를
  `":is_complete,:summer_fit,:winter_fit,:springfall_fit,"` 으로 변경.
- `parse_outfit` 의 `row["is_complete"] = ...` 블록 바로 뒤에 추가:

```python
    # 계절 적합 사전계산 (0/1/2) — 규칙·값 의미: db/season_fit.py
    row["summer_fit"] = season_fit.summer_fit(row)
    row["winter_fit"] = season_fit.winter_fit(row)
    row["springfall_fit"] = season_fit.springfall_fit(row)
```

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest && uv run ruff check .`
Expected: 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/schema.py src/playmcp_server/db/build_db.py \
  tests/test_schema.py tests/test_build_db.py
git commit -m "feat: 스키마 fit 3컬럼·인덱스 + 빌드 시 season_fit 계산"
```

---

### Task 3: 파생 CLI `db/derive_fit.py`

**Files:**
- Create: `src/playmcp_server/db/derive_fit.py`
- Test: `tests/test_derive_fit.py` (신규)

**Interfaces:**
- Consumes: Task 1 의 fit 함수들, Task 2 의 스키마(신규 DB) — 단, 컬럼 없는 구버전 DB 에도 동작(ALTER 로 추가)
- Produces: `derive(conn: sqlite3.Connection) -> dict[str, dict[int, int]]` (컬럼 추가·갱신·인덱스 생성 후 계절별 값 분포 반환 — 멱등), CLI `python -m playmcp_server.db.derive_fit [--db <경로>]`. Task 4 의 테스트 픽스처들이 `derive()` 를 호출한다.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_derive_fit.py` 를 생성:

```python
"""derive_fit — 기존 DB 에 fit 컬럼 파생(멱등) 검증."""

import sqlite3

from playmcp_server.db import derive_fit, schema


def _conn_with(rows: list[dict]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    for r in rows:
        cols = {k: v for k, v in r.items() if k != "_id"}
        keys = ["id", "image_url", "style", *cols.keys()]
        ph = ",".join("?" * len(keys))
        conn.execute(
            f"INSERT INTO outfits ({','.join(keys)}) VALUES ({ph})",
            [r["_id"], f"u/{r['_id']}", "모던", *cols.values()],
        )
    conn.commit()
    return conn


def test_derive_populates_fit_columns() -> None:
    conn = _conn_with([
        {"_id": "a", "top_category": "티셔츠", "top_sleeve": "반팔",
         "top_warmth": "시원"},
        {"_id": "b", "outer_category": "패딩"},
    ])
    dist = derive_fit.derive(conn)
    got = dict(conn.execute(
        "SELECT id, summer_fit || winter_fit || springfall_fit FROM outfits"
    ).fetchall())
    # a: 여름 1군 / 겨울 부적합(반팔) / 봄가을 1군
    assert got["a"] == "101"
    # b: 여름 부적합(아우터) / 겨울 적합·2군(아우터, 라벨 결측) / 봄가을 부적합(패딩)
    assert got["b"] == "020"
    assert dist["summer_fit"] == {0: 1, 1: 1}


def test_derive_idempotent() -> None:
    conn = _conn_with([
        {"_id": "a", "top_category": "티셔츠", "top_sleeve": "반팔"},
    ])
    d1 = derive_fit.derive(conn)
    d2 = derive_fit.derive(conn)  # 두 번 실행해도 동일 (ALTER 재시도 없음)
    assert d1 == d2


def test_derive_adds_columns_to_legacy_db() -> None:
    # fit 컬럼이 없는 구버전 스키마에도 ALTER 로 추가된다
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE outfits ("
        "id TEXT PRIMARY KEY, image_url TEXT, style TEXT,"
        "top_category TEXT, top_sleeve TEXT, top_warmth TEXT,"
        "bottom_category TEXT, bottom_warmth TEXT, bottom_length TEXT,"
        "outer_category TEXT, outer_sleeve TEXT, outer_warmth TEXT,"
        "outer_material TEXT,"
        "dress_category TEXT, dress_sleeve TEXT, dress_warmth TEXT,"
        "dress_length TEXT, deleted_at TEXT)"
    )
    conn.execute(
        "INSERT INTO outfits (id, image_url, style, top_category, top_sleeve)"
        " VALUES ('x', 'u/x', '모던', '티셔츠', '반팔')"
    )
    conn.commit()
    derive_fit.derive(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(outfits)")}
    assert {"summer_fit", "winter_fit", "springfall_fit"} <= cols
    row = conn.execute("SELECT summer_fit FROM outfits").fetchone()
    assert row[0] == 2  # 상의 존재 + 보온 결측 → 2군
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_derive_fit.py -v`
Expected: FAIL — `ImportError` (derive_fit 모듈 없음)

- [ ] **Step 3: 구현**

`src/playmcp_server/db/derive_fit.py` 를 생성:

```python
"""기존 outfits DB 에 계절 적합(fit) 컬럼을 파생한다(멱등).

CLI:  python -m playmcp_server.db.derive_fit [--db <경로>]   # 기본: 동봉 DB

컬럼이 없으면 ALTER TABLE 로 추가하고, 전 행을 db/season_fit.py 규칙으로
갱신한 뒤 조회용 인덱스를 만든다. 완료 후 계절별 0/1/2 분포를 stderr 로
출력한다(빌드타임 감사 지점). 원천 JSON 재파싱은 필요 없다 — 규칙 입력이
전부 기존 컬럼이다.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

from playmcp_server.db.season_fit import (
    springfall_fit,
    summer_fit,
    winter_fit,
)

logger = logging.getLogger("playmcp_server.db.derive_fit")

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "clothing.db"

_FIT_FUNCS = {
    "summer_fit": summer_fit,
    "winter_fit": winter_fit,
    "springfall_fit": springfall_fit,
}

_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_outfits_{col} "
    "ON outfits(style, {col}) WHERE deleted_at IS NULL"
)


def derive(conn: sqlite3.Connection) -> dict[str, dict[int, int]]:
    """fit 3컬럼을 추가(없으면)·갱신하고 계절별 값 분포를 돌려준다."""
    conn.row_factory = sqlite3.Row
    have = {r[1] for r in conn.execute("PRAGMA table_info(outfits)")}
    for col in _FIT_FUNCS:
        if col not in have:
            conn.execute(f"ALTER TABLE outfits ADD COLUMN {col} INTEGER")
    updates = [
        (summer_fit(row), winter_fit(row), springfall_fit(row), row["id"])
        for row in conn.execute("SELECT * FROM outfits")
    ]
    conn.executemany(
        "UPDATE outfits SET summer_fit = ?, winter_fit = ?, "
        "springfall_fit = ? WHERE id = ?",
        updates,
    )
    for col in _FIT_FUNCS:
        conn.execute(_INDEX_SQL.format(col=col))
    conn.commit()
    return {
        col: dict(
            conn.execute(
                f"SELECT {col}, COUNT(*) FROM outfits GROUP BY {col}"
            ).fetchall()
        )
        for col in _FIT_FUNCS
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    parser = argparse.ArgumentParser(description="outfits DB 계절 fit 파생")
    parser.add_argument("--db", default=str(_DEFAULT_DB))
    args = parser.parse_args()
    path = Path(args.db)
    if not path.exists():
        raise SystemExit(f"outfits DB 가 없습니다: {path}")
    conn = sqlite3.connect(path)
    try:
        dist = derive(conn)
    finally:
        conn.close()
    for col, d in dist.items():
        logger.info("%s 분포: %s", col, d)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest && uv run ruff check .`
Expected: 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/derive_fit.py tests/test_derive_fit.py
git commit -m "feat: derive_fit CLI — 기존 DB 에 fit 컬럼 멱등 파생"
```

---

### Task 4: 런타임 전환 + 동봉 DB 파생

**Files:**
- Modify: `src/playmcp_server/db/repository.py` (`sample_outfits` + import)
- Modify: `tests/test_repository.py`, `tests/test_recommend.py` (픽스처 derive 적용 + 신규 테스트)
- Modify: `src/playmcp_server/data/clothing.db` (derive 실행 결과 — 커밋 포함)

**Interfaces:**
- Consumes: `SEASON_FIT_COLS` (Task 1), `derive_fit.derive` (Task 3), 기존 `season_order_by`
- Produces: `sample_outfits(style, n, season)` 이 fit 컬럼 필터 + 1군 우선 정렬 사용 (시그니처 불변). `season_where` 는 이 시점부터 미사용(삭제는 Task 5).

- [ ] **Step 1: 실패하는 테스트 작성 + 픽스처 갱신**

(1) `tests/test_repository.py` — `_repo_with` 에 derive 적용 (fit 컬럼이 NULL 이면 새 필터에 전멸하므로):

```python
def _repo_with(rows):
    import sqlite3

    from playmcp_server.db import derive_fit, schema
    from playmcp_server.db.repository import SQLiteOutfitRepository

    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    for r in rows:
        cols = {k: v for k, v in r.items() if k != "_id"}
        keys = ["id", "image_url", "style", *cols.keys()]
        ph = ",".join("?" * len(keys))
        conn.execute(
            f"INSERT INTO outfits ({','.join(keys)}) VALUES ({ph})",
            [r["_id"], f"u/{r['_id']}", "모던", *cols.values()],
        )
    conn.commit()
    derive_fit.derive(conn)  # 계절 필터는 파생된 fit 컬럼을 쓴다
    return SQLiteOutfitRepository(conn)
```

(2) 같은 파일의 `test_summer_prefers_short_sleeve_strongly` 에서 비선호군을
긴팔 → **7부소매**로 교체 (긴팔은 PR #12 부터 하드 제외라 검증이 공허해짐):

```python
def test_summer_prefers_short_sleeve_strongly() -> None:
    # 반팔(선호)·7부소매(허용·비선호) 각 20건. n=1 반복 추출로 반팔 지배 확인.
    rows = []
    for i in range(20):
        rows.append({"_id": f"s{i}", "top_sleeve": "반팔", "is_complete": 1})
        rows.append({"_id": f"h{i}", "top_sleeve": "7부소매", "is_complete": 1})
    repo = _repo_with(rows)
    short = sum(
        1
        for _ in range(100)
        if repo.sample_outfits(style="모던", n=1, season="여름")[0].top_sleeve
        == "반팔"
    )
    assert short >= 80, f"반팔 선택 {short}/100 — 편향 약함"
```

(3) 같은 파일 끝에 1군 우선 테스트 추가:

```python
def test_sample_prefers_tier1_over_tier2() -> None:
    # 1군 2건 + 2군 18건, n=2 → 항상 1군만 나온다 (tier 정렬은 결정적)
    rows = [
        {"_id": "c1", "top_category": "티셔츠", "top_sleeve": "반팔",
         "top_warmth": "시원"},
        {"_id": "c2", "top_category": "티셔츠", "top_sleeve": "반팔",
         "top_warmth": "시원"},
    ]
    for i in range(18):
        rows.append({"_id": f"m{i}", "top_category": "티셔츠",
                     "top_sleeve": "반팔"})  # 보온 결측 → 2군
    repo = _repo_with(rows)
    for _ in range(20):
        got = {
            o.id for o in repo.sample_outfits(style="모던", n=2, season="여름")
        }
        assert got == {"c1", "c2"}


def test_sample_fills_with_tier2_when_tier1_short() -> None:
    rows = [
        {"_id": "c1", "top_category": "티셔츠", "top_sleeve": "반팔",
         "top_warmth": "시원"},
        {"_id": "m1", "top_category": "티셔츠", "top_sleeve": "반팔"},
    ]
    repo = _repo_with(rows)
    got = {o.id for o in repo.sample_outfits(style="모던", n=2, season="여름")}
    assert got == {"c1", "m1"}
```

(4) `tests/test_recommend.py` — 픽스처 3개(`small_db`·`seasonal_db`·`winter_db`)
각각에서 `conn.commit()` 과 `conn.close()` 사이에 derive 호출을 추가하고,
파일 상단 import 에 `derive_fit` 를 더한다:

```python
from playmcp_server.db import derive_fit, repository, schema
```

```python
    conn.commit()
    derive_fit.derive(conn)  # 계절 필터용 fit 컬럼 파생
    conn.close()
```

(5) `tests/test_recommend.py` 끝에 실 DB 분포 가드 추가 (§1 실측치 고정):

```python
def test_real_db_fit_distribution() -> None:
    """동봉 DB 의 파생 fit 분포가 설계 문서 실측과 일치하는지 가드."""
    real = (
        Path(__file__).resolve().parent.parent
        / "src/playmcp_server/data/clothing.db"
    )
    if not real.exists():
        pytest.skip("packaged clothing.db 없음")
    conn = sqlite3.connect(f"file:{real}?mode=ro", uri=True)
    base = (
        "FROM outfits WHERE deleted_at IS NULL "
        "AND (is_complete IS NULL OR is_complete = 1)"
    )

    def counts(col: str) -> tuple:
        return conn.execute(
            f"SELECT SUM({col} >= 1), SUM({col} = 1) {base}"
        ).fetchone()

    assert counts("summer_fit") == (66094, 54790)
    assert counts("winter_fit") == (16835, 11227)
    assert counts("springfall_fit") == (145760, 145408)
    conn.close()
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_repository.py tests/test_recommend.py -v`
Expected: `test_sample_prefers_tier1_over_tier2` FAIL(구 코드는 20건 균등
랜덤), `test_real_db_fit_distribution` 은 동봉 DB 에 fit 컬럼이 없어
`OperationalError` FAIL — 둘 다 정상. `test_sample_fills_with_tier2_when_tier1_short`
는 신·구 코드 모두 통과하는 회귀 방지용. 기존 테스트는 전부 PASS 유지.

- [ ] **Step 3: repository 구현**

`src/playmcp_server/db/repository.py`:

(1) import 교체:

```python
from playmcp_server.db.season import season_order_by
from playmcp_server.db.season_fit import SEASON_FIT_COLS
```

(2) `sample_outfits` 본문 교체:

```python
    def sample_outfits(
        self, *, style: str, n: int, season: str | None = None
    ) -> list[Outfit]:
        # 완성 코디만 추천(항상). NULL 은 통과 — 실 DB 는 0/1, 테스트 편의.
        where = (
            "style = ? AND deleted_at IS NULL "
            "AND (is_complete IS NULL OR is_complete = 1)"
        )
        params: list[object] = [style]
        order = "RANDOM()"
        fit_col = SEASON_FIT_COLS.get(season) if season else None
        if fit_col:
            # 파생된 계절 적합 컬럼(0/1/2)으로 필터, 1군(값 1) 우선.
            where += f" AND {fit_col} >= 1"
            order = f"({fit_col} <> 1)"
            order_expr, op = season_order_by(season)
            if order_expr:
                order += ", " + order_expr
                params.extend(op)
            else:
                order += ", RANDOM()"
        # SQLite 는 음수 LIMIT 을 "무제한"으로 취급 → 방어적 클램프.
        params.append(max(0, n))
        rows = self._conn.execute(
            f"SELECT * FROM outfits WHERE {where} ORDER BY {order} LIMIT ?",
            params,
        )
        return [_outfit(r) for r in rows]
```

- [ ] **Step 4: 동봉 DB 파생 실행**

Run: `uv run python -m playmcp_server.db.derive_fit`
Expected: stderr 에 3컬럼 분포 로그. 이어서 분포 확인:

Run: `uv run pytest tests/test_recommend.py::test_real_db_fit_distribution -v`
Expected: PASS (불일치 시 규칙 이식 버그 — season_fit 을 의심하고 보고)

- [ ] **Step 5: 전체 통과 확인**

Run: `uv run pytest && uv run ruff check .`
Expected: 전체 PASS (기존 여름·겨울 통합 테스트, 성능 가드 3콜 포함)

- [ ] **Step 6: 커밋 (DB 파일 포함)**

```bash
git add src/playmcp_server/db/repository.py src/playmcp_server/data/clothing.db \
  tests/test_repository.py tests/test_recommend.py
git commit -m "feat: 샘플링을 fit 컬럼 필터 + 1군 우선으로 전환, 동봉 DB 파생"
```

---

### Task 5: season.py 정리 — season_where 삭제

**Files:**
- Modify: `src/playmcp_server/db/season.py`
- Modify: `tests/test_season.py`

**Interfaces:**
- Consumes: 없음
- Produces: `season.py` 는 `SEASONS`·`resolve_season`·`season_order_by`(+점수 함수)만 export. `season_where`·`_ne`·`_not_in`·`_WARMTH_COLS`·`_SLEEVE_COLS` 삭제 (유일 소비자였던 repository 는 Task 4 에서 전환 완료, 규칙은 Task 1 의 season_fit 이 보유).

- [ ] **Step 1: season.py 정리**

- 모듈 docstring 을 교체:

```python
"""계절 결정 체인 + 소프트 선호(가중 랜덤 정렬).

resolve_season: 명시 파라미터 > 현재 월(KST) 로 계절을 항상 확정한다.
계절 적합 하드 규칙은 빌드타임에 사전계산된다 — db/season_fit.py 참고
(outfits 의 summer/winter/springfall_fit 컬럼, repository 가 필터로 사용).
이 모듈은 그 위에서 순서만 정한다: 정렬키 = 정규화랜덤(0~1) − 0.85 × 선호점수.
"""
```

- `season_where` 함수, `_ne`, `_not_in`, `_WARMTH_COLS`, `_SLEEVE_COLS` 를 삭제.
- `resolve_season`·`_kst`·`_season_for_month`·`_SOFT_BIAS`·`_RAND01`·
  `_summer_score`·`_winter_score`·`season_order_by` 는 그대로 유지.

- [ ] **Step 2: test_season.py 정리**

- import 에서 `season_where` 제거.
- 다음 테스트 삭제 (동일 케이스가 Task 1 의 `tests/test_season_fit.py` 로 이전됨):
  `test_summer_excludes_warm_coat_maxi`,
  `test_summer_v2_excludes_outer_longsleeve_knit_hoodie`,
  `test_winter_excludes_cool_sleeveless_mini_bratop`,
  `test_winter_requires_outer_or_warm_layer`,
  `test_springfall_excludes_padding_fur_mustang`,
  `test_unknown_season_no_filter`, 그리고 미사용이 된 `_kept` 헬퍼와
  `_insert` 헬퍼(점수 테스트의 `_score` 만 남으면 `_insert` 는 삭제).
- 유지: `test_seasons_set`, `resolve_season` 테스트 4종,
  `test_summer_score_values`, `test_winter_score_values`,
  `test_order_by_only_summer_winter`, `db` 픽스처와 `_score` 헬퍼.

- [ ] **Step 3: 전체 통과 확인**

Run: `uv run pytest && uv run ruff check .`
Expected: 전체 PASS, 린트 위반 0건 (미사용 import·헬퍼 없음)

- [ ] **Step 4: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "refactor: season_where 삭제 — 계절 규칙은 season_fit 단일 소스로"
```
