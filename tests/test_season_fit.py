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
