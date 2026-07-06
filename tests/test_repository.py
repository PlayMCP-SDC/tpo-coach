"""SQLiteOutfitRepository 검증 (in-memory 연결)."""

import sqlite3

import pytest

from playmcp_server.db import schema
from playmcp_server.db.repository import SQLiteOutfitRepository

_COLS = (
    "id,image_url,style,substyle,"
    "top_category,top_length,bottom_category,bottom_length,"
    "dress_category,dress_length,deleted_at"
)


@pytest.fixture
def repo() -> SQLiteOutfitRepository:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO outfits ({_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            # id, url, style, substyle, top_cat, top_len, bot_cat, bot_len,
            # dress_cat, dress_len, deleted_at
            ("o1", "u/o1", "모던", "톰보이", "블라우스", None,
             "팬츠", "롱", None, None, None),
            ("o2", "u/o2", "스트리트", "스트리트", "티셔츠", "노멀",
             "청바지", "발목", None, None, None),
            ("o3", "u/o3", "모던", "페미닌", None, None,
             None, None, "드레스", "미니", None),
            # soft-deleted → 모든 조회에서 제외돼야 함
            ("o4", "u/o4", "모던", "톰보이", "셔츠", None,
             None, None, None, None, "2026-07-01"),
        ],
    )
    conn.commit()
    return SQLiteOutfitRepository(conn)


def test_get_outfit_found(repo: SQLiteOutfitRepository) -> None:
    o = repo.get_outfit("o1")
    assert o is not None
    assert o.style == "모던"
    assert o.bottom_category == "팬츠"
    assert o.bottom_length == "롱"


def test_get_outfit_missing(repo: SQLiteOutfitRepository) -> None:
    assert repo.get_outfit("nope") is None


def test_get_outfit_excludes_soft_deleted(repo: SQLiteOutfitRepository) -> None:
    assert repo.get_outfit("o4") is None


def test_find_by_style(repo: SQLiteOutfitRepository) -> None:
    # o4 는 soft-deleted 라 모던이어도 제외
    assert {o.id for o in repo.find_outfits(style="모던")} == {"o1", "o3"}


def test_find_by_substyle(repo: SQLiteOutfitRepository) -> None:
    assert {o.id for o in repo.find_outfits(substyle="페미닌")} == {"o3"}


def test_find_by_category_across_parts(repo: SQLiteOutfitRepository) -> None:
    assert {o.id for o in repo.find_outfits(category="드레스")} == {"o3"}
    assert {o.id for o in repo.find_outfits(category="청바지")} == {"o2"}


def test_find_combined_filters(repo: SQLiteOutfitRepository) -> None:
    assert {o.id for o in repo.find_outfits(style="모던", category="팬츠")} == {
        "o1"
    }


def test_find_limit(repo: SQLiteOutfitRepository) -> None:
    assert len(repo.find_outfits(style="모던", limit=1)) == 1


def test_get_repository_reads_env_path(tmp_path, monkeypatch) -> None:
    """CLOTHING_DB_PATH 가 가리키는 read-only DB 를 연다."""
    from playmcp_server.db import repository

    db_path = tmp_path / "t.db"
    conn = sqlite3.connect(db_path)
    schema.init_schema(conn)
    conn.execute(
        "INSERT INTO outfits (id,image_url,style) VALUES ('x','u/x','모던')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("CLOTHING_DB_PATH", str(db_path))
    repository.reset_repository()
    try:
        repo = repository.get_repository()
        assert repo.get_outfit("x") is not None
    finally:
        repository.reset_repository()


def test_get_repository_is_read_only(tmp_path, monkeypatch) -> None:
    from playmcp_server.db import repository

    db_path = tmp_path / "t.db"
    conn = sqlite3.connect(db_path)
    schema.init_schema(conn)
    conn.commit()
    conn.close()

    monkeypatch.setenv("CLOTHING_DB_PATH", str(db_path))
    repository.reset_repository()
    try:
        repo = repository.get_repository()
        with pytest.raises(sqlite3.OperationalError):
            repo._conn.execute(
                "INSERT INTO outfits (id,image_url,style) "
                "VALUES ('y','u/y','모던')"
            )
    finally:
        repository.reset_repository()


def test_sample_outfits_only_style_and_active(repo: SQLiteOutfitRepository) -> None:
    # "모던" 활성은 o1, o3 (o4 는 soft-deleted 라 제외)
    ids = {o.id for o in repo.sample_outfits(style="모던", n=10)}
    assert ids == {"o1", "o3"}


def test_sample_outfits_respects_n(repo: SQLiteOutfitRepository) -> None:
    assert len(repo.sample_outfits(style="모던", n=1)) == 1


def test_sample_outfits_unknown_style_empty(repo: SQLiteOutfitRepository) -> None:
    assert repo.sample_outfits(style="없는스타일", n=3) == []


def test_sample_outfits_returns_outfit_objects(repo: SQLiteOutfitRepository) -> None:
    out = repo.sample_outfits(style="스트리트", n=3)
    assert len(out) == 1
    assert out[0].id == "o2"
    assert out[0].bottom_category == "청바지"


def test_sample_outfits_negative_n_returns_empty(repo: SQLiteOutfitRepository) -> None:
    # 음수 n 은 SQLite 에서 무제한(LIMIT -1)이 되므로 0 으로 막아 빈 결과를 보장한다
    assert repo.sample_outfits(style="모던", n=-1) == []


def test_outfit_has_season_fields() -> None:
    from playmcp_server.models import Outfit

    o = Outfit(
        id="x", image_url="u", style="모던",
        top_sleeve="반팔", top_material="린넨", top_warmth="시원",
        bottom_warmth="중립",
    )
    assert o.top_sleeve == "반팔"
    assert o.top_material == "린넨"
    assert o.top_warmth == "시원"
    assert o.outer_sleeve is None  # 기본값 None
    assert o.dress_warmth is None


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


# --- clothing_items (개별 의류) : get_item / find_bottoms ---

_ICOLS = "id,name,category,gender,color,subcategory,deleted_at"
_ICOLS_SEASON = "id,name,category,gender,color,subcategory,season,deleted_at"


@pytest.fixture
def items_repo() -> SQLiteOutfitRepository:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?)",
        [
            # id, name, category, gender, color, subcategory, deleted_at
            # 상의 — find_bottoms 에는 절대 안 나와야 함(색이 같아도)
            ("t1", "n", "top", "남성", "파랑", "셔츠", None),
            # 하의
            ("bk1", "n", "bottom", "남성", "검정", "팬츠", None),
            ("bk2", "n", "bottom", "여성", "검정", "스커트", None),
            ("bl1", "n", "bottom", "여성", "파랑", "청바지", None),
            ("bl2", "n", "bottom", "공용", "파랑", "팬츠", None),
            ("og1", "n", "bottom", "남성", "주황", "팬츠", None),
            # soft-deleted 하의 → 모든 조회에서 제외돼야 함
            ("del", "n", "bottom", "남성", "검정", "팬츠", "2026-07-01"),
        ],
    )
    conn.commit()
    return SQLiteOutfitRepository(conn)


def test_get_item_found(items_repo: SQLiteOutfitRepository) -> None:
    it = items_repo.get_item("bk1")
    assert it is not None
    assert it.category == "bottom"
    assert it.color == "검정"
    assert it.subcategory == "팬츠"


def test_get_item_missing(items_repo: SQLiteOutfitRepository) -> None:
    assert items_repo.get_item("nope") is None


def test_get_item_excludes_soft_deleted(items_repo: SQLiteOutfitRepository) -> None:
    assert items_repo.get_item("del") is None


def test_find_bottoms_by_color(items_repo: SQLiteOutfitRepository) -> None:
    got = items_repo.find_bottoms(["검정"])
    # 상의(t1)·삭제행(del)은 제외, 검정 하의만
    assert {it.id for it in got} == {"bk1", "bk2"}
    assert all(it.category == "bottom" and it.color == "검정" for it in got)


def test_find_bottoms_excludes_tops_of_same_color(
    items_repo: SQLiteOutfitRepository,
) -> None:
    # t1 은 파랑 '상의' — 파랑으로 조회해도 하의만 나와야 함
    assert {it.id for it in items_repo.find_bottoms(["파랑"])} == {"bl1", "bl2"}


def test_find_bottoms_unknown_color_empty(
    items_repo: SQLiteOutfitRepository,
) -> None:
    assert items_repo.find_bottoms(["빨강"]) == []


def test_find_bottoms_no_colors_empty(items_repo: SQLiteOutfitRepository) -> None:
    assert items_repo.find_bottoms([]) == []


def test_find_bottoms_nonpositive_limit_empty(
    items_repo: SQLiteOutfitRepository,
) -> None:
    assert items_repo.find_bottoms(["검정"], limit=0) == []
    assert items_repo.find_bottoms(["검정"], limit=-1) == []


def test_find_bottoms_respects_limit(items_repo: SQLiteOutfitRepository) -> None:
    assert len(items_repo.find_bottoms(["검정"], limit=1)) == 1


def test_find_bottoms_gender_filter(items_repo: SQLiteOutfitRepository) -> None:
    # '여성' → 여성 + 공용 포함, 남성 제외
    assert {it.id for it in items_repo.find_bottoms(["파랑"], gender="여성")} == {
        "bl1",
        "bl2",
    }
    # '남성' → 남성만(파랑엔 공용 bl2 도 있어야?) — bl2 는 공용이므로 남성 필터에도 포함
    assert {it.id for it in items_repo.find_bottoms(["파랑"], gender="남성")} == {
        "bl2",
    }
    # 검정: 남성 bk1 + (공용 없음) → bk1 만
    assert {it.id for it in items_repo.find_bottoms(["검정"], gender="남성")} == {
        "bk1",
    }


def test_find_bottoms_empty_gender_no_filter(
    items_repo: SQLiteOutfitRepository,
) -> None:
    # '' / None 은 성별 필터 없이 전부(여성 bl1 + 공용 bl2)
    assert {it.id for it in items_repo.find_bottoms(["파랑"], gender="")} == {
        "bl1",
        "bl2",
    }
    assert {it.id for it in items_repo.find_bottoms(["파랑"], gender=None)} == {
        "bl1",
        "bl2",
    }


def test_find_bottoms_round_robin_diversity(
    items_repo: SQLiteOutfitRepository,
) -> None:
    # 검정 2점·주황 1점, limit=2 → 색별 라운드로빈이라 한 색이 독점하지 않는다.
    # (naive 하게 검정만 채우면 {검정} 이 됨 → 인터리브 검증)
    got = items_repo.find_bottoms(["검정", "주황"], limit=2)
    assert len(got) == 2
    assert {it.color for it in got} == {"검정", "주황"}


def test_find_tops_by_color(items_repo: SQLiteOutfitRepository) -> None:
    # find_tops 는 find_bottoms 의 반대: top 카테고리만, 하의는 제외
    got = items_repo.find_tops(["파랑"])
    assert {it.id for it in got} == {"t1"}
    assert all(it.category == "top" for it in got)


def test_find_tops_excludes_bottoms_of_same_color(
    items_repo: SQLiteOutfitRepository,
) -> None:
    # bk1 은 검정 '하의' — 검정으로 조회해도 상의만(없으면 빈 목록) 나와야 함
    assert items_repo.find_tops(["검정"]) == []


# --- clothing_items : season 필터 ---


@pytest.fixture
def seasonal_items_repo() -> SQLiteOutfitRepository:
    """같은 색이라도 계절이 다른 하의/상의를 담은 저장소(계절 필터 검증용)."""
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS_SEASON}) VALUES (?,?,?,?,?,?,?,?)",
        [
            # id, name, category, gender, color, subcategory, season, deleted_at
            ("bk_sf", "n", "bottom", "남성", "검정", "팬츠", "spring_fall", None),
            ("bk_su", "n", "bottom", "남성", "검정", "반바지", "summer", None),
            ("bk_wi", "n", "bottom", "남성", "검정", "팬츠", "winter", None),
            ("t_sf", "n", "top", "남성", "흰색", "셔츠", "spring_fall", None),
            ("t_su", "n", "top", "남성", "흰색", "반팔티", "summer", None),
        ],
    )
    conn.commit()
    return SQLiteOutfitRepository(conn)


def test_find_bottoms_filters_by_season(
    seasonal_items_repo: SQLiteOutfitRepository,
) -> None:
    got = seasonal_items_repo.find_bottoms(["검정"], season="여름")
    assert {it.id for it in got} == {"bk_su"}


def test_find_bottoms_no_season_returns_all_seasons(
    seasonal_items_repo: SQLiteOutfitRepository,
) -> None:
    got = seasonal_items_repo.find_bottoms(["검정"])
    assert {it.id for it in got} == {"bk_sf", "bk_su", "bk_wi"}


def test_find_bottoms_unknown_season_no_filter(
    seasonal_items_repo: SQLiteOutfitRepository,
) -> None:
    # 미지원 계절 문자열은 필터 없이 전부 반환(하위 호환)
    got = seasonal_items_repo.find_bottoms(["검정"], season="장마")
    assert {it.id for it in got} == {"bk_sf", "bk_su", "bk_wi"}


def test_find_tops_filters_by_season(
    seasonal_items_repo: SQLiteOutfitRepository,
) -> None:
    got = seasonal_items_repo.find_tops(["흰색"], season="봄가을")
    assert {it.id for it in got} == {"t_sf"}


def test_find_tops_no_season_returns_all_seasons(
    seasonal_items_repo: SQLiteOutfitRepository,
) -> None:
    got = seasonal_items_repo.find_tops(["흰색"])
    assert {it.id for it in got} == {"t_sf", "t_su"}


def test_sample_applies_season_filter() -> None:
    repo = _repo_with([
        {"_id": "keep", "bottom_length": "미디"},
        {"_id": "drop", "bottom_length": "맥시"},   # 여름 배제
    ])
    got = {o.id for o in repo.sample_outfits(style="모던", n=10, season="여름")}
    assert got == {"keep"}


def test_sample_no_season_returns_all() -> None:
    repo = _repo_with([
        {"_id": "a", "bottom_length": "맥시"},
        {"_id": "b", "bottom_length": "미디"},
    ])
    got = {o.id for o in repo.sample_outfits(style="모던", n=10)}
    assert got == {"a", "b"}


def test_sample_excludes_incomplete() -> None:
    repo = _repo_with([
        {"_id": "keep", "is_complete": 1},
        {"_id": "null_ok"},                 # is_complete 미지정(NULL) → 통과
        {"_id": "drop", "is_complete": 0},  # 불완전 → 제외
    ])
    got = {o.id for o in repo.sample_outfits(style="모던", n=10)}
    assert got == {"keep", "null_ok"}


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


def test_outfit_maps_gender_and_slot_colors() -> None:
    repo = _repo_with([
        {"_id": "g1", "gender": "여성", "top_color": "흰색",
         "bottom_color": "파랑", "outer_color": "검정", "dress_color": None},
    ])
    o = repo.get_outfit("g1")
    assert o is not None
    assert o.gender == "여성"
    assert o.top_color == "흰색"
    assert o.bottom_color == "파랑"
    assert o.outer_color == "검정"
    assert o.dress_color is None


def test_sample_outfits_gender_filter() -> None:
    repo = _repo_with([
        {"_id": "m1", "gender": "남성"},
        {"_id": "m2", "gender": "남성"},
        {"_id": "f1", "gender": "여성"},
    ])
    got_m = {o.id for o in repo.sample_outfits(style="모던", n=10, gender="남성")}
    assert got_m == {"m1", "m2"}
    got_f = {o.id for o in repo.sample_outfits(style="모던", n=10, gender="여성")}
    assert got_f == {"f1"}


def test_sample_outfits_no_gender_returns_all() -> None:
    # None / 빈 문자열 / 미지원 값은 필터 없음 (find_bottoms 와 동일한 방어 패턴)
    repo = _repo_with([
        {"_id": "m1", "gender": "남성"},
        {"_id": "f1", "gender": "여성"},
    ])
    for g in (None, "", "공용"):
        got = {o.id for o in repo.sample_outfits(style="모던", n=10, gender=g)}
        assert got == {"m1", "f1"}, f"gender={g!r} 는 필터가 없어야 한다"


def test_sample_outfits_gender_filter_excludes_null_gender() -> None:
    # 성별 필터 시 gender 미지정(NULL·원본 K-Fashion) 행은 제외된다
    repo = _repo_with([
        {"_id": "m1", "gender": "남성"},
        {"_id": "legacy"},  # gender NULL
    ])
    got = {o.id for o in repo.sample_outfits(style="모던", n=10, gender="남성")}
    assert got == {"m1"}


def test_outfit_maps_from_legacy_db_without_new_columns() -> None:
    # 동봉 구 DB(신규 컬럼 없음)에서도 조회가 동작해야 한다 — 값은 None 으로.
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE outfits ("
        "id TEXT PRIMARY KEY, image_url TEXT, style TEXT, substyle TEXT,"
        "top_category TEXT, top_length TEXT, top_sleeve TEXT,"
        "top_material TEXT, top_warmth TEXT,"
        "bottom_category TEXT, bottom_length TEXT,"
        "bottom_material TEXT, bottom_warmth TEXT,"
        "outer_category TEXT, outer_length TEXT, outer_sleeve TEXT,"
        "outer_material TEXT, outer_warmth TEXT,"
        "dress_category TEXT, dress_length TEXT, dress_sleeve TEXT,"
        "dress_material TEXT, dress_warmth TEXT,"
        "is_complete INTEGER, summer_fit INTEGER, winter_fit INTEGER,"
        "springfall_fit INTEGER,"
        "created_at TEXT, updated_at TEXT, deleted_at TEXT)"
    )
    conn.execute(
        "INSERT INTO outfits (id,image_url,style) VALUES ('old','u/old','모던')"
    )
    repo = SQLiteOutfitRepository(conn)
    o = repo.get_outfit("old")
    assert o is not None
    assert o.gender is None
    assert o.top_color is None


def test_outfit_maps_new_columns() -> None:
    repo = _repo_with([
        {"_id": "z", "top_sleeve": "반팔",
         "top_material": "린넨", "top_warmth": "시원"},
    ])
    o = repo.sample_outfits(style="모던", n=1)[0]
    assert o.top_sleeve == "반팔"
    assert o.top_material == "린넨"
    assert o.top_warmth == "시원"


def test_get_repository_rejects_non_sqlite_file(tmp_path, monkeypatch) -> None:
    # LFS 포인터/손상 다운로드를 첫 쿼리 전에 명확한 에러로 잡는다
    from playmcp_server.db import repository

    fake = tmp_path / "t.db"
    fake.write_text("version https://git-lfs.github.com/spec/v1\n")
    monkeypatch.setenv("CLOTHING_DB_PATH", str(fake))
    repository.reset_repository()
    try:
        with pytest.raises(ValueError, match="SQLite DB 가 아닙니다"):
            repository.get_repository()
    finally:
        repository.reset_repository()
