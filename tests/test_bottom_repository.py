"""SQLiteBottomRepository 검증 (in-memory bottom_items 연결).

독립 하의 카탈로그(items_bottom.db / bottom_items) 전용 저장소.
gender 도메인은 '공용'|'여성' 뿐 — '남성' 행은 존재하지 않는다.
"""

import sqlite3

import pytest

from playmcp_server.db.bottom_repository import SQLiteBottomRepository
from playmcp_server.db.build_bottom_items import init_schema

_BCOLS = (
    "id,category,subcategory,color,length,gender,season,image_url,source,"
    "created_at,updated_at,deleted_at"
)


def _row(
    id_: str, *, subcategory: str, color: str, gender: str, season: str = "spring_fall"
) -> tuple:
    return (
        id_, "bottom", subcategory, color, "미디", gender, season,
        f"https://cdn/items/{id_}.webp", "items-gen",
        "2026-07-01T00:00:00", "2026-07-01T00:00:00", None,
    )


@pytest.fixture
def bottom_repo() -> SQLiteBottomRepository:
    conn = sqlite3.connect(":memory:")
    init_schema(conn)
    conn.executemany(
        f"INSERT INTO bottom_items ({_BCOLS}) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            # 하의 — 공용(pants) / 여성(skirt)
            _row("bk1", subcategory="pants", color="검정", gender="공용"),
            _row("bk2", subcategory="skirt", color="검정", gender="여성"),
            _row("bl1", subcategory="skirt", color="파랑", gender="여성"),
            _row("bl2", subcategory="pants", color="파랑", gender="공용"),
            _row("og1", subcategory="pants", color="주황", gender="공용"),
            # soft-deleted 하의 → 모든 조회에서 제외돼야 함
            (
                "del", "bottom", "pants", "검정", "미디", "공용", "spring_fall",
                "https://cdn/items/del.webp", "items-gen",
                "2026-07-01T00:00:00", "2026-07-01T00:00:00", "2026-07-01",
            ),
        ],
    )
    conn.commit()
    return SQLiteBottomRepository(conn)


def test_find_bottoms_by_color(bottom_repo: SQLiteBottomRepository) -> None:
    got = bottom_repo.find_bottoms(["검정"])
    # 삭제행(del)은 제외, 검정 하의만
    assert {it.id for it in got} == {"bk1", "bk2"}
    assert all(it.category == "bottom" and it.color == "검정" for it in got)


def test_find_bottoms_returns_only_requested_color(
    bottom_repo: SQLiteBottomRepository,
) -> None:
    # 파랑으로 조회하면 파랑 하의만 나와야 함(다른 색 혼입 없음)
    got = bottom_repo.find_bottoms(["파랑"])
    assert {it.id for it in got} == {"bl1", "bl2"}
    assert all(it.color == "파랑" for it in got)


def test_find_bottoms_unknown_color_empty(
    bottom_repo: SQLiteBottomRepository,
) -> None:
    assert bottom_repo.find_bottoms(["빨강"]) == []


def test_find_bottoms_no_colors_empty(
    bottom_repo: SQLiteBottomRepository,
) -> None:
    assert bottom_repo.find_bottoms([]) == []


def test_find_bottoms_nonpositive_limit_empty(
    bottom_repo: SQLiteBottomRepository,
) -> None:
    assert bottom_repo.find_bottoms(["검정"], limit=0) == []
    assert bottom_repo.find_bottoms(["검정"], limit=-1) == []


def test_find_bottoms_respects_limit(bottom_repo: SQLiteBottomRepository) -> None:
    assert len(bottom_repo.find_bottoms(["검정"], limit=1)) == 1


def test_find_bottoms_gender_filter(bottom_repo: SQLiteBottomRepository) -> None:
    # '여성' → 여성 + 공용 포함
    assert {it.id for it in bottom_repo.find_bottoms(["파랑"], gender="여성")} == {
        "bl1",
        "bl2",
    }
    # '남성' → 공용만(여성 전용 스커트 제외). bottom_items 엔 '남성' 행이 없다.
    assert {it.id for it in bottom_repo.find_bottoms(["파랑"], gender="남성")} == {
        "bl2",
    }
    # 검정 남성: 공용 bk1 만(여성 스커트 bk2 제외)
    assert {it.id for it in bottom_repo.find_bottoms(["검정"], gender="남성")} == {
        "bk1",
    }


def test_find_bottoms_empty_gender_no_filter(
    bottom_repo: SQLiteBottomRepository,
) -> None:
    # '' / None 은 성별 필터 없이 전부(여성 bl1 + 공용 bl2)
    assert {it.id for it in bottom_repo.find_bottoms(["파랑"], gender="")} == {
        "bl1",
        "bl2",
    }
    assert {it.id for it in bottom_repo.find_bottoms(["파랑"], gender=None)} == {
        "bl1",
        "bl2",
    }


def test_find_bottoms_round_robin_diversity(
    bottom_repo: SQLiteBottomRepository,
) -> None:
    # 검정 2점·주황 1점, limit=2 → 색별 라운드로빈이라 한 색이 독점하지 않는다.
    got = bottom_repo.find_bottoms(["검정", "주황"], limit=2)
    assert len(got) == 2
    assert {it.color for it in got} == {"검정", "주황"}


@pytest.fixture
def season_bottom_repo() -> SQLiteBottomRepository:
    """검정 하의를 기장별(숏/미디/롱)로 갖춘 DB — season 필터 검증용."""
    conn = sqlite3.connect(":memory:")
    init_schema(conn)
    conn.executemany(
        f"INSERT INTO bottom_items ({_BCOLS}) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            _row("short1", subcategory="shorts", color="검정", gender="공용",
                 season="summer"),
            _row("mid1", subcategory="pants", color="검정", gender="공용",
                 season="spring_fall"),
            _row("long1", subcategory="pants", color="검정", gender="공용",
                 season="winter"),
        ],
    )
    conn.commit()
    return SQLiteBottomRepository(conn)


def test_find_bottoms_season_summer_only_matches(
    season_bottom_repo: SQLiteBottomRepository,
) -> None:
    got = season_bottom_repo.find_bottoms(["검정"], season="여름")
    assert {it.id for it in got} == {"short1"}


def test_find_bottoms_season_winter_only_matches(
    season_bottom_repo: SQLiteBottomRepository,
) -> None:
    got = season_bottom_repo.find_bottoms(["검정"], season="겨울")
    assert {it.id for it in got} == {"long1"}


def test_find_bottoms_season_springfall_matches_only_springfall(
    season_bottom_repo: SQLiteBottomRepository,
) -> None:
    got = season_bottom_repo.find_bottoms(["검정"], season="봄가을")
    assert {it.id for it in got} == {"mid1"}


def test_find_bottoms_no_season_filter_returns_all(
    season_bottom_repo: SQLiteBottomRepository,
) -> None:
    assert {it.id for it in season_bottom_repo.find_bottoms(["검정"], season=None)} == {
        "short1", "mid1", "long1",
    }
    assert {it.id for it in season_bottom_repo.find_bottoms(["검정"], season="")} == {
        "short1", "mid1", "long1",
    }


def test_find_bottoms_maps_row_fields(bottom_repo: SQLiteBottomRepository) -> None:
    # bottom_items 행 → ClothingItem 매핑: K-Fashion 전용 필드는 None
    it = bottom_repo.find_bottoms(["주황"])[0]
    assert it.id == "og1"
    assert it.name == "og1"  # name=id
    assert it.category == "bottom"
    assert it.subcategory == "pants"
    assert it.source == "items-gen"
    assert it.image_url == "https://cdn/items/og1.webp"
    assert it.colors is None and it.label_color is None
    assert it.season == "spring_fall" and it.shot is None and it.src_path is None
    assert it.width is None and it.height is None
