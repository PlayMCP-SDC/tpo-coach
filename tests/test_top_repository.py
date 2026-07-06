"""SQLiteTopRepository 검증 (in-memory top_items 연결).

독립 상의/아우터 카탈로그(items_top.db / top_items) 전용 저장소.
category('top'|'outer') 로는 필터하지 않는다 — 색만 맞으면 둘 다 후보.
"""

import sqlite3

import pytest

from playmcp_server.db.build_top_items import init_schema
from playmcp_server.db.top_repository import SQLiteTopRepository

_TCOLS = (
    "id,category,subcategory,color,variant,gender,season,image_url,source,"
    "created_at,updated_at,deleted_at"
)


def _row(
    id_: str, *, category: str = "top", subcategory: str, color: str, gender: str,
    season: str = "spring_fall",
) -> tuple:
    return (
        id_, category, subcategory, color, "long", gender, season,
        f"https://cdn/items/{id_}.webp", "items-gen",
        "2026-07-01T00:00:00", "2026-07-01T00:00:00", None,
    )


@pytest.fixture
def top_repo() -> SQLiteTopRepository:
    conn = sqlite3.connect(":memory:")
    init_schema(conn)
    conn.executemany(
        f"INSERT INTO top_items ({_TCOLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            # 상의 — 공용(tshirt) / 여성(blouse)
            _row("bk1", subcategory="tshirt", color="검정", gender="공용"),
            _row("bk2", subcategory="blouse", color="검정", gender="여성"),
            # 아우터 — 색만 맞으면 category 무관하게 후보
            _row("bl1", category="outer", subcategory="cardigan", color="파랑",
                 gender="여성"),
            _row("bl2", subcategory="tshirt", color="파랑", gender="공용"),
            _row("og1", subcategory="tshirt", color="주황", gender="공용"),
            # soft-deleted → 모든 조회에서 제외돼야 함
            (
                "del", "top", "tshirt", "검정", "long", "공용", "spring_fall",
                "https://cdn/items/del.webp", "items-gen",
                "2026-07-01T00:00:00", "2026-07-01T00:00:00", "2026-07-01",
            ),
        ],
    )
    conn.commit()
    return SQLiteTopRepository(conn)


def test_find_tops_by_color(top_repo: SQLiteTopRepository) -> None:
    got = top_repo.find_tops(["검정"])
    assert {it.id for it in got} == {"bk1", "bk2"}
    assert all(it.color == "검정" for it in got)


def test_find_tops_includes_both_categories(top_repo: SQLiteTopRepository) -> None:
    # 파랑으로 조회하면 top/outer 구분 없이 색만 맞는 것 모두 반환돼야 함
    got = top_repo.find_tops(["파랑"])
    assert {it.id for it in got} == {"bl1", "bl2"}
    assert {it.category for it in got} == {"top", "outer"}


def test_find_tops_unknown_color_empty(top_repo: SQLiteTopRepository) -> None:
    assert top_repo.find_tops(["빨강"]) == []


def test_find_tops_no_colors_empty(top_repo: SQLiteTopRepository) -> None:
    assert top_repo.find_tops([]) == []


def test_find_tops_nonpositive_limit_empty(top_repo: SQLiteTopRepository) -> None:
    assert top_repo.find_tops(["검정"], limit=0) == []
    assert top_repo.find_tops(["검정"], limit=-1) == []


def test_find_tops_respects_limit(top_repo: SQLiteTopRepository) -> None:
    assert len(top_repo.find_tops(["검정"], limit=1)) == 1


def test_find_tops_gender_filter(top_repo: SQLiteTopRepository) -> None:
    # '여성' → 여성 + 공용 포함
    assert {it.id for it in top_repo.find_tops(["파랑"], gender="여성")} == {
        "bl1", "bl2",
    }
    # '남성' → 공용만(여성 전용 카디건 제외)
    assert {it.id for it in top_repo.find_tops(["파랑"], gender="남성")} == {
        "bl2",
    }
    assert {it.id for it in top_repo.find_tops(["검정"], gender="남성")} == {
        "bk1",
    }


def test_find_tops_empty_gender_no_filter(top_repo: SQLiteTopRepository) -> None:
    assert {it.id for it in top_repo.find_tops(["파랑"], gender="")} == {
        "bl1", "bl2",
    }
    assert {it.id for it in top_repo.find_tops(["파랑"], gender=None)} == {
        "bl1", "bl2",
    }


def test_find_tops_round_robin_diversity(top_repo: SQLiteTopRepository) -> None:
    # 검정 2점·주황 1점, limit=2 → 색별 라운드로빈이라 한 색이 독점하지 않는다.
    got = top_repo.find_tops(["검정", "주황"], limit=2)
    assert len(got) == 2
    assert {it.color for it in got} == {"검정", "주황"}


@pytest.fixture
def season_top_repo() -> SQLiteTopRepository:
    """검정 상의를 계절별(여름/봄가을/겨울)로 갖춘 DB — season 필터 검증용."""
    conn = sqlite3.connect(":memory:")
    init_schema(conn)
    conn.executemany(
        f"INSERT INTO top_items ({_TCOLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            _row("summer1", subcategory="tshirt", color="검정", gender="공용",
                 season="summer"),
            _row("sf1", subcategory="tshirt", color="검정", gender="공용",
                 season="spring_fall"),
            _row("winter1", subcategory="knit", color="검정", gender="공용",
                 season="winter"),
        ],
    )
    conn.commit()
    return SQLiteTopRepository(conn)


def test_find_tops_season_summer_only_matches(
    season_top_repo: SQLiteTopRepository,
) -> None:
    got = season_top_repo.find_tops(["검정"], season="여름")
    assert {it.id for it in got} == {"summer1"}


def test_find_tops_season_winter_only_matches(
    season_top_repo: SQLiteTopRepository,
) -> None:
    got = season_top_repo.find_tops(["검정"], season="겨울")
    assert {it.id for it in got} == {"winter1"}


def test_find_tops_season_springfall_only_matches(
    season_top_repo: SQLiteTopRepository,
) -> None:
    got = season_top_repo.find_tops(["검정"], season="봄가을")
    assert {it.id for it in got} == {"sf1"}


def test_find_tops_no_season_filter_returns_all(
    season_top_repo: SQLiteTopRepository,
) -> None:
    assert {it.id for it in season_top_repo.find_tops(["검정"], season=None)} == {
        "summer1", "sf1", "winter1",
    }
    assert {it.id for it in season_top_repo.find_tops(["검정"], season="")} == {
        "summer1", "sf1", "winter1",
    }


def test_find_tops_maps_row_fields(top_repo: SQLiteTopRepository) -> None:
    it = top_repo.find_tops(["주황"])[0]
    assert it.id == "og1"
    assert it.name == "og1"  # name=id
    assert it.category == "top"
    assert it.subcategory == "tshirt"
    assert it.source == "items-gen"
    assert it.image_url == "https://cdn/items/og1.webp"
    assert it.colors is None and it.label_color is None
    assert it.season == "spring_fall" and it.shot is None and it.src_path is None
    assert it.width is None and it.height is None
