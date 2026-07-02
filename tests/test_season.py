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
    season_where,
)


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    yield conn
    conn.close()


def _insert(conn, oid, **cols):
    keys = ["id", "image_url", "style", *cols.keys()]
    ph = ",".join("?" * len(keys))
    conn.execute(
        f"INSERT INTO outfits ({','.join(keys)}) VALUES ({ph})",
        [oid, f"u/{oid}", "모던", *cols.values()],
    )


def _kept(conn, season):
    frag, params = season_where(season)
    sql = "SELECT id FROM outfits WHERE deleted_at IS NULL"
    if frag:
        sql += " AND " + frag
    return {r[0] for r in conn.execute(sql, params)}


def test_seasons_set() -> None:
    assert SEASONS == {"봄가을", "여름", "겨울"}


def test_summer_excludes_warm_coat_maxi(db) -> None:
    _insert(db, "ok", top_warmth="시원", bottom_length="미디")
    _insert(db, "warm", outer_warmth="따뜻")          # 따뜻 → 탈락
    _insert(db, "coat", outer_category="코트")         # 코트 → 탈락
    _insert(db, "maxi", bottom_length="맥시")          # 맥시 → 탈락
    _insert(db, "null", top_warmth=None)               # 결측 → 통과
    db.commit()
    assert _kept(db, "여름") == {"ok", "null"}


def test_summer_v2_excludes_outer_longsleeve_knit_hoodie(db) -> None:
    _insert(db, "ok", top_sleeve="반팔", top_category="티셔츠")
    _insert(db, "half", top_sleeve="7부소매")           # 7부 → 통과
    _insert(db, "nulls")                                 # 전부 결측 → 통과
    _insert(db, "cardi", outer_category="가디건")        # 아우터 → 탈락
    _insert(db, "long", top_sleeve="긴팔")               # 긴팔 상의 → 탈락
    _insert(db, "dlong", dress_sleeve="긴팔")            # 긴팔 원피스 → 탈락
    _insert(db, "knit", top_category="니트웨어")         # 니트웨어 → 탈락
    _insert(db, "hood", top_category="후드티")           # 후드티 → 탈락
    db.commit()
    assert _kept(db, "여름") == {"ok", "half", "nulls"}


def test_winter_excludes_cool_sleeveless_mini_bratop(db) -> None:
    _insert(db, "ok", top_warmth="따뜻", top_sleeve="긴팔", bottom_length="발목")
    _insert(db, "cool", top_warmth="시원")             # 시원 → 탈락
    _insert(db, "sleeve", top_sleeve="반팔")           # 반팔 → 탈락
    _insert(db, "mini", dress_length="미니")           # 미니 → 탈락
    _insert(db, "bra", top_category="브라탑")          # 브라탑 → 탈락
    _insert(db, "midi", bottom_length="미디")          # (v2) 미디 하의 → 탈락
    _insert(db, "knee", dress_length="니렝스")         # (v2) 니렝스 원피스 → 탈락
    _insert(db, "maxi", bottom_length="맥시")          # (v3) 보온 근거 없음 → 탈락
    db.commit()
    assert _kept(db, "겨울") == {"ok"}


def test_winter_requires_outer_or_warm_layer(db) -> None:
    # (v3) 포함형: 아우터 또는 보온 상의·원피스가 있어야 겨울 통과
    _insert(db, "outer", outer_category="재킷")        # 아우터 → 통과
    _insert(db, "warmtop", top_warmth="따뜻")          # 보온 소재 상의 → 통과
    _insert(db, "knit", top_category="니트웨어")       # 니트 → 통과
    _insert(db, "hood", top_category="후드티")         # 후드 → 통과
    _insert(db, "warmdress", dress_warmth="따뜻")      # 보온 원피스 → 통과
    _insert(db, "thin", top_category="티셔츠", top_sleeve="긴팔")  # 얇은 한 장 → 탈락
    _insert(db, "empty")                               # 전부 결측 → 탈락
    db.commit()
    assert _kept(db, "겨울") == {
        "outer", "warmtop", "knit", "hood", "warmdress"
    }


def test_springfall_excludes_padding_fur_mustang(db) -> None:
    _insert(db, "wool", outer_warmth="따뜻", outer_category="코트",
            outer_material="울/캐시미어")                            # 통과
    _insert(db, "linen", top_warmth="시원")                          # 통과
    _insert(db, "pad", outer_category="패딩")                        # 패딩 → 탈락
    _insert(db, "fur", outer_category="코트", outer_material="퍼")   # 퍼 → 탈락
    _insert(db, "must", outer_category="점퍼",
            outer_material="무스탕")                                 # 무스탕 → 탈락
    _insert(db, "multi", outer_category="코트",
            outer_material="벨벳,퍼")                                # 다중값 → 탈락
    db.commit()
    assert _kept(db, "봄가을") == {"wool", "linen"}


def test_unknown_season_no_filter(db) -> None:
    _insert(db, "a", outer_category="패딩")
    db.commit()
    assert season_where("겨울잠") == ("", [])
    assert _kept(db, "겨울잠") == {"a"}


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
