"""계절 하드 필터 SQL 조각 — 실제 SQLite 로 배제 동작 검증."""

import sqlite3
from datetime import datetime

import pytest

from playmcp_server.db import schema
from playmcp_server.db.season import (
    SEASONS,
    _summer_score,
    _winter_score,
    resolve_season,
    season_order_by,
)


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    yield conn
    conn.close()


def test_seasons_set() -> None:
    assert SEASONS == {"봄가을", "여름", "겨울"}


def _score(db, expr, **cols):
    keys = ["id", "image_url", "style", *cols.keys()]
    ph = ",".join("?" * len(keys))
    db.execute(
        f"INSERT INTO outfits ({','.join(keys)}) VALUES ({ph})",
        ["s", "u/s", "모던", *cols.values()],
    )
    val = db.execute(f"SELECT {expr} FROM outfits WHERE id='s'").fetchone()[0]
    db.execute("DELETE FROM outfits WHERE id='s'")
    return val


def test_summer_score_values(db) -> None:
    e = _summer_score()
    assert _score(db, e, top_sleeve="반팔") == 1.0
    assert _score(db, e, top_sleeve="민소매") == 1.0
    assert _score(db, e, top_sleeve="캡") == 1.0
    assert _score(db, e, dress_sleeve="민소매") == 1.0  # 원피스 코디도 만점
    assert _score(db, e, top_sleeve="긴팔") == 0.0
    assert _score(db, e, dress_sleeve="긴팔") == 0.0
    assert _score(db, e, top_sleeve=None) == 0.0


def test_winter_score_values(db) -> None:
    e = _winter_score()
    assert _score(db, e, outer_category="코트") == 1.0            # 따뜻 아우터
    assert _score(db, e, outer_category="점퍼", outer_warmth="따뜻") == 1.0
    assert _score(db, e, outer_category="재킷") == 0.5            # 일반 아우터
    assert _score(db, e, top_category="니트웨어") == 0.5
    assert _score(db, e, top_warmth="따뜻") == 0.5
    assert _score(db, e, dress_warmth="따뜻") == 0.5
    assert _score(db, e) == 0.0                                   # 전부 결측


def test_order_by_only_summer_winter() -> None:
    assert season_order_by("봄가을") == ("", [])
    assert season_order_by("없는계절") == ("", [])
    sql, params = season_order_by("여름")
    assert params == [0.85] and "?" in sql


def test_resolve_season_explicit_wins() -> None:
    # 유효한 명시값은 월과 무관하게 그대로
    assert resolve_season("여름", now=datetime(2026, 1, 15)) == "여름"
    assert resolve_season("겨울", now=datetime(2026, 7, 2)) == "겨울"


def test_resolve_season_invalid_falls_back_to_month() -> None:
    # 미지원 문자열은 무시하고 월 기본값으로 폴백
    assert resolve_season("겨울잠", now=datetime(2026, 7, 2)) == "여름"


def test_resolve_season_none_uses_current_month() -> None:
    # now 미주입 시에도 항상 유효한 계절을 돌려준다
    assert resolve_season(None) in SEASONS


@pytest.mark.parametrize(
    ("month", "season"),
    [
        (1, "겨울"), (2, "겨울"), (3, "봄가을"), (5, "봄가을"),
        (6, "여름"), (8, "여름"), (9, "봄가을"), (10, "봄가을"),
        (11, "겨울"), (12, "겨울"),
    ],
)
def test_resolve_season_month_boundaries(month: int, season: str) -> None:
    assert resolve_season(None, now=datetime(2026, month, 1)) == season
