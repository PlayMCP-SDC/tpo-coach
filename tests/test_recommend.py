"""셋업 추천 도구 — 순수 헬퍼 + 도구 동작 검증."""

import sqlite3
import time
from pathlib import Path

import pytest

from playmcp_server.db import derive_fit, repository, schema
from playmcp_server.db.vocab import STYLES
from playmcp_server.models import Outfit
from playmcp_server.tools.recommend import (
    _clamp_n,
    _format_outfit,
    _interleave,
    _no_valid_styles_msg,
    _normalize_styles,
    _recommend,
)


def test_season_list_matches_canonical() -> None:
    from playmcp_server.db.season import SEASONS
    from playmcp_server.tools.recommend import _SEASON_LIST

    assert set(_SEASON_LIST) == SEASONS


def test_clamp_n_bounds() -> None:
    assert _clamp_n(0) == 1
    assert _clamp_n(1) == 1
    assert _clamp_n(3) == 3
    assert _clamp_n(10) == 10
    assert _clamp_n(999) == 10


def test_format_outfit_has_image_and_parts() -> None:
    o = Outfit(
        id="a",
        image_url="https://img/a.jpg",
        style="로맨틱",
        substyle="페미닌",
        top_category="블라우스",
        top_length="크롭",
        bottom_category="스커트",
        bottom_length="미니",
    )
    block = _format_outfit(o)
    assert "![" in block and "https://img/a.jpg" in block
    assert "로맨틱" in block and "페미닌" in block
    assert "블라우스" in block and "스커트" in block


def test_format_outfit_skips_absent_parts() -> None:
    o = Outfit(id="b", image_url="u/b", style="페미닌", dress_category="드레스")
    block = _format_outfit(o)
    assert "드레스" in block
    assert "상의" not in block and "하의" not in block


@pytest.fixture
def small_db(tmp_path, monkeypatch):
    """style 로 조회 가능한 작은 read-write 임시 DB 를 싱글턴에 물린다."""
    db = tmp_path / "t.db"
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO outfits "
        "(id,image_url,style,substyle,top_category,bottom_category) "
        "VALUES (?,?,?,?,?,?)",
        [
            ("a", "https://img/a.jpg", "로맨틱", "로맨틱", "블라우스", "스커트"),
            ("b", "https://img/b.jpg", "로맨틱", None, "니트웨어", "팬츠"),
            ("c", "https://img/c.jpg", "스트리트", None, "티셔츠", "청바지"),
        ],
    )
    conn.commit()
    derive_fit.derive(conn)  # 계절 필터용 fit 컬럼 파생
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


def test_recommend_two_styles_distributes(small_db) -> None:
    # small_db: 로맨틱 a·b(2건) + 스트리트 c(1건)
    out = _recommend(
        ["로맨틱", "스트리트"], 3, title="", label_styles=False, season="봄가을"
    )
    assert out.count("![코디]") == 3  # 총 3개
    assert "https://img/c.jpg" in out  # 스트리트도 포함(단일이면 안 나옴)


def test_recommend_appends_ai_notice_when_outfits_present(small_db) -> None:
    # AI 기본법 표시 요건: 코디가 1건 이상이면 AI 생성 이미지 각주를 붙인다
    from playmcp_server.tools.recommend import _AI_NOTICE

    out = _recommend(
        ["로맨틱"], 2, title="", label_styles=False, season="봄가을"
    )
    assert out.rstrip().endswith(_AI_NOTICE)


def test_recommend_all_invalid_returns_guidance(small_db) -> None:
    out = _recommend(["xx", "yy"], 3, title="", label_styles=False)
    assert "지원하는 스타일이 없습니다" in out
    assert "스트리트" in out


def test_recommend_no_ai_notice_when_no_valid_styles(small_db) -> None:
    # 유효 스타일이 없는 안내 응답에는 AI 각주를 붙이지 않는다
    from playmcp_server.tools.recommend import _AI_NOTICE

    out = _recommend(["xx", "yy"], 3, title="", label_styles=False)
    assert _AI_NOTICE not in out


@pytest.fixture
def gender_db(tmp_path, monkeypatch):
    """gender 필터 통합 검증용 임시 DB. 모던 남성 2건 + 여성 1건."""
    db = tmp_path / "g.db"
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO outfits (id,image_url,style,top_category,gender) "
        "VALUES (?,?,?,?,?)",
        [
            ("gm1", "https://img/gm1.jpg", "모던", "티셔츠", "남성"),
            ("gm2", "https://img/gm2.jpg", "모던", "셔츠", "남성"),
            ("gf1", "https://img/gf1.jpg", "모던", "블라우스", "여성"),
        ],
    )
    conn.commit()
    derive_fit.derive(conn)
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.fixture
def seasonal_db(tmp_path, monkeypatch):
    """계절 라벨이 있는 임시 DB — 여름 필터 통합 검증용.

    여름 적합 2건(s1·s2) + 부적합 3건(w1 긴팔, w2 니트웨어, w3 아우터).
    """
    db = tmp_path / "s.db"
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO outfits (id,image_url,style,top_category,top_sleeve,"
        "outer_category,top_warmth) VALUES (?,?,?,?,?,?,?)",
        [
            ("s1", "https://img/s1.jpg", "모던", "티셔츠", "반팔", None, "시원"),
            ("s2", "https://img/s2.jpg", "모던", "블라우스", "민소매", None, None),
            ("w1", "https://img/w1.jpg", "모던", "티셔츠", "긴팔", None, None),
            ("w2", "https://img/w2.jpg", "모던", "니트웨어", "반팔", None, None),
            ("w3", "https://img/w3.jpg", "모던", "티셔츠", "반팔", "가디건", None),
        ],
    )
    conn.commit()
    derive_fit.derive(conn)  # 계절 필터용 fit 컬럼 파생
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.fixture
def winter_db(tmp_path, monkeypatch):
    """겨울 필터 통합 검증용 임시 DB.

    겨울 적합 2건(k1 코트, k2 패딩) + '얇은 상의 한 장' 플랜트 2건(t1·t2).
    """
    db = tmp_path / "w.db"
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO outfits (id,image_url,style,top_category,top_sleeve,"
        "outer_category) VALUES (?,?,?,?,?,?)",
        [
            ("k1", "https://img/k1.jpg", "모던", "니트웨어", "긴팔", "코트"),
            ("k2", "https://img/k2.jpg", "모던", "티셔츠", "긴팔", "패딩"),
            ("t1", "https://img/t1.jpg", "모던", "티셔츠", "긴팔", None),
            ("t2", "https://img/t2.jpg", "모던", "셔츠", "긴팔", None),
        ],
    )
    conn.commit()
    derive_fit.derive(conn)  # 계절 필터용 fit 컬럼 파생
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_winter_recommendation_has_no_thin_outfits(
    winter_db, client_session
) -> None:
    # 겨울 추천엔 '얇은 상의 한 장' 코디가 0건, 부족하면 채우지 않고 안내
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "겨울 데이트", "styles": ["모던"],
             "n": 5, "season": "겨울"},
        )
    text = res.content[0].text
    for bad in ("t1", "t2"):
        assert f"https://img/{bad}.jpg" not in text
    assert text.count("![코디]") == 2
    assert "2건뿐" in text


@pytest.mark.asyncio
async def test_summer_recommendation_has_no_offseason_items(
    seasonal_db, client_session
) -> None:
    # 여름 추천엔 긴팔·니트·아우터가 0건, 부족하면 채우지 않고 안내
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "여름 휴가", "styles": ["모던"],
             "n": 5, "season": "여름"},
        )
    text = res.content[0].text
    for bad in ("w1", "w2", "w3"):
        assert f"https://img/{bad}.jpg" not in text
    assert text.count("![코디]") == 2
    assert "2건뿐" in text


@pytest.mark.asyncio
async def test_by_style_defaults_to_resolved_season(
    seasonal_db, client_session, monkeypatch
) -> None:
    # by_style 에서 season 생략 → 서버가 확정한 계절로 필터된다
    from playmcp_server.tools import recommend as rec

    monkeypatch.setattr(rec, "resolve_season", lambda s, now=None: "여름")
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "모던", "n": 5}
        )
    text = res.content[0].text
    for bad in ("w1", "w2", "w3"):
        assert f"https://img/{bad}.jpg" not in text
    assert text.count("![코디]") == 2


@pytest.mark.asyncio
async def test_by_style_returns_only_that_style(small_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "로맨틱", "n": 5}
        )
    text = res.content[0].text
    assert "https://img/a.jpg" in text or "https://img/b.jpg" in text
    assert "https://img/c.jpg" not in text  # 스트리트는 제외


@pytest.mark.asyncio
async def test_by_style_invalid_style_lists_options(
    small_db, client_session
) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "없는스타일"}
        )
    text = res.content[0].text
    assert "없는스타일" in text and "스트리트" in text


@pytest.mark.asyncio
async def test_by_style_response_has_ai_notice(small_db, client_session) -> None:
    from playmcp_server.tools.recommend import _AI_NOTICE

    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "로맨틱", "n": 2}
        )
    text = res.content[0].text
    assert text.rstrip().endswith(_AI_NOTICE)


@pytest.mark.asyncio
async def test_by_style_invalid_style_response_has_no_ai_notice(
    small_db, client_session
) -> None:
    from playmcp_server.tools.recommend import _AI_NOTICE

    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "없는스타일"}
        )
    text = res.content[0].text
    assert _AI_NOTICE not in text


@pytest.mark.asyncio
async def test_by_situation_response_has_ai_notice(
    small_db, client_session
) -> None:
    from playmcp_server.tools.recommend import _AI_NOTICE

    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "주말 소개팅", "styles": ["로맨틱"],
             "n": 2, "season": "봄가을"},
        )
    text = res.content[0].text
    assert text.rstrip().endswith(_AI_NOTICE)


@pytest.mark.asyncio
async def test_by_situation_multi_style_distributes(small_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "주말 소개팅", "styles": ["로맨틱", "스트리트"],
             "n": 3, "season": "봄가을"},
        )
    text = res.content[0].text
    assert "주말 소개팅" in text          # 상황 echo
    assert "로맨틱" in text and "스트리트" in text  # 사용 스타일 표기 + 코디 다양성
    assert text.count("![코디]") == 3


@pytest.mark.asyncio
async def test_by_situation_heading_omits_styles_absent_from_results(
    small_db, client_session
) -> None:
    # "모던" 은 small_db 에 행이 없음 → 결과에 못 나오므로 머리말에도 없어야 한다
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "여행", "styles": ["로맨틱", "모던"],
             "n": 2, "season": "봄가을"},
        )
    text = res.content[0].text
    assert "로맨틱" in text          # 결과가 있는 스타일은 표기
    assert "모던" not in text        # 결과에 없는 스타일은 머리말에 광고 안 함
    assert text.count("![코디]") == 2


@pytest.mark.asyncio
async def test_by_situation_filters_invalid_styles(small_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "여행", "styles": ["로맨틱", "없는거"],
             "n": 3, "season": "봄가을"},
        )
    text = res.content[0].text
    assert "지원하는 스타일이 없습니다" not in text  # 유효분(로맨틱)으로 진행
    assert "![코디]" in text


@pytest.mark.asyncio
async def test_by_situation_all_invalid_guides(small_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "여행", "styles": ["xx", "yy"], "season": "봄가을"},
        )
    text = res.content[0].text
    assert "지원하는 스타일이 없습니다" in text and "스트리트" in text


@pytest.mark.asyncio
async def test_by_situation_description_lists_all_styles(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_situation")
    desc = tool.inputSchema["properties"]["styles"].get("description", "")
    for s in STYLES:
        assert s in desc, f"styles 설명에 '{s}' 누락"


@pytest.mark.asyncio
async def test_by_situation_schema_advertises_style_enum(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_situation")
    items = tool.inputSchema["properties"]["styles"]["items"]
    assert set(items.get("enum", [])) == set(STYLES)


@pytest.mark.asyncio
async def test_by_style_schema_advertises_season_enum(client_session) -> None:
    # 스타일 도구도 상황 도구와 동일하게 계절 enum 을 스키마에 광고해야 한다
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_style")
    enum = tool.inputSchema["properties"]["season"].get("enum", [])
    assert {"봄가을", "여름", "겨울"} <= set(enum)


@pytest.mark.asyncio
async def test_tools_listed_with_honest_annotations(
    small_db, client_session
) -> None:
    async with client_session() as client:
        result = await client.list_tools()
    by_name = {t.name: t for t in result.tools}
    assert "recommend_outfits_by_style" in by_name
    assert "recommend_outfits_by_situation" in by_name
    # 랜덤 표본이라 idempotent 가 아님을 정직하게 신고
    anno = by_name["recommend_outfits_by_style"].annotations
    assert anno.idempotentHint is False
    assert anno.readOnlyHint is True


def test_sample_perf_on_real_db(monkeypatch) -> None:
    """동봉 DB 가 있으면 최다 스타일 표본이 1초 내에 끝나는지 가드."""
    real = (
        Path(__file__).resolve().parent.parent
        / "src/playmcp_server/data/clothing.db"
    )
    if not real.exists():
        pytest.skip("packaged clothing.db 없음")
    monkeypatch.setenv("CLOTHING_DB_PATH", str(real))
    repository.reset_repository()
    try:
        repo = repository.get_repository()
        t0 = time.perf_counter()
        out = repo.sample_outfits(style="스트리트", n=3)
        elapsed = time.perf_counter() - t0
        t1 = time.perf_counter()
        out_summer = repo.sample_outfits(style="스트리트", n=3, season="여름")
        elapsed_summer = time.perf_counter() - t1
        t2 = time.perf_counter()
        out_winter = repo.sample_outfits(style="스트리트", n=3, season="겨울")
        elapsed_winter = time.perf_counter() - t2
    finally:
        repository.reset_repository()
    assert len(out) == 3
    assert elapsed < 1.0, f"sample 너무 느림: {elapsed:.3f}s (p99 3s 위험)"
    assert len(out_summer) == 3
    assert elapsed_summer < 1.0, (
        f"여름 필터 sample 너무 느림: {elapsed_summer:.3f}s (p99 3s 위험)"
    )
    assert len(out_winter) == 3
    assert elapsed_winter < 1.0, (
        f"겨울 필터 sample 너무 느림: {elapsed_winter:.3f}s (p99 3s 위험)"
    )


def test_normalize_styles_dedup_order_filter() -> None:
    assert _normalize_styles(["모던", "모던", "없는거", "로맨틱"]) == ["모던", "로맨틱"]


def test_normalize_styles_all_invalid_empty() -> None:
    assert _normalize_styles(["xx", "yy"]) == []


def test_no_valid_styles_msg_echoes_and_lists() -> None:
    msg = _no_valid_styles_msg(["xx"])
    assert "xx" in msg
    assert "스트리트" in msg and "클래식" in msg


def _mk(oid: str, style: str) -> Outfit:
    return Outfit(id=oid, image_url=f"u/{oid}", style=style)


def test_interleave_round_robin() -> None:
    a = [_mk("a0", "모던"), _mk("a1", "모던"), _mk("a2", "모던")]
    b = [_mk("b0", "로맨틱"), _mk("b1", "로맨틱")]
    assert [o.id for o in _interleave([a, b])] == ["a0", "b0", "a1", "b1", "a2"]


def test_interleave_skips_empty_pool() -> None:
    a = [_mk("a0", "모던")]
    assert [o.id for o in _interleave([[], a])] == ["a0"]


def test_recommend_passes_season(monkeypatch) -> None:
    # _recommend 가 season 을 sample_outfits 로 그대로 넘기는지 확인
    from playmcp_server.tools import recommend as rec

    seen = {}

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            seen["season"] = season
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 1, title="", label_styles=False, season="여름"
    )
    assert seen["season"] == "여름"
    assert "![코디]" in out


def test_recommend_passes_gender(monkeypatch) -> None:
    # _recommend 가 gender 를 sample_outfits 로 그대로 넘기는지 확인
    from playmcp_server.tools import recommend as rec

    seen = {}

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            seen["gender"] = gender
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 1, title="", label_styles=False, season="여름", gender="여성"
    )
    assert seen["gender"] == "여성"
    assert "![코디]" in out


@pytest.mark.asyncio
async def test_by_situation_accepts_season(small_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "여름 소개팅", "styles": ["로맨틱"],
             "n": 2, "season": "여름"},
        )
    text = res.content[0].text
    # 여름 필터로도 결과가 나옴(small_db 는 기장/보온 결측→통과)
    assert "![코디]" in text


def test_recommend_resolves_missing_season(monkeypatch) -> None:
    # season 미지정이어도 _recommend 가 항상 유효한 계절로 확정해 넘긴다
    from playmcp_server.db.season import SEASONS
    from playmcp_server.tools import recommend as rec

    seen = {}

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            seen["season"] = season
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    rec._recommend(["모던"], 1, title="", label_styles=False, season=None)
    assert seen["season"] in SEASONS


def test_recommend_appends_notice_when_pool_short(monkeypatch) -> None:
    # 풀이 요청 개수보다 적으면 채우지 않고 안내 한 줄을 붙인다
    from playmcp_server.tools import recommend as rec

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 5, title="", label_styles=False, season="여름"
    )
    assert out.count("![코디]") == 1
    assert "1건뿐" in out


def test_recommend_appends_gender_hint_when_gender_filtered_and_short(
    monkeypatch,
) -> None:
    # gender 필터가 적용되고 풀이 부족하면 "성별 조건을 빼고" 안내를 덧붙인다
    from playmcp_server.tools import recommend as rec

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 5, title="", label_styles=False, season="여름", gender="여성"
    )
    assert out.count("![코디]") == 1
    assert "1건뿐" in out
    assert "성별 조건" in out


def test_recommend_no_gender_hint_when_gender_not_specified(monkeypatch) -> None:
    # gender 를 지정하지 않았으면 성별 관련 안내를 붙이지 않는다
    from playmcp_server.tools import recommend as rec

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 5, title="", label_styles=False, season="여름"
    )
    assert out.count("![코디]") == 1
    assert "성별 조건" not in out


def test_recommend_empty_with_gender_appends_gender_hint(monkeypatch) -> None:
    # gender 필터가 적용된 상태에서 0건이면 "성별 조건을 빼고" 안내를 덧붙인다
    from playmcp_server.tools import recommend as rec

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            return []

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 3, title="", label_styles=False, season="여름", gender="여성"
    )
    assert "찾지 못했습니다" in out
    assert "성별 조건" in out


def test_recommend_empty_without_gender_keeps_message(monkeypatch) -> None:
    # gender 미지정 0건이면 기존 안내 문구 그대로 (성별 안내 없음)
    from playmcp_server.tools import recommend as rec

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            return []

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 3, title="", label_styles=False, season="여름", gender=None
    )
    assert out == (
        "해당 조건의 코디를 찾지 못했습니다. 다른 스타일/계절로 시도해 보세요."
    )


def test_recommend_no_ai_notice_when_empty(monkeypatch) -> None:
    # 0건 응답에는 AI 생성 이미지 각주를 붙이지 않는다
    from playmcp_server.tools import recommend as rec
    from playmcp_server.tools.recommend import _AI_NOTICE

    class _Fake:
        def sample_outfits(self, *, style, n, season=None, gender=None):
            return []

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 3, title="", label_styles=False, season="여름"
    )
    assert _AI_NOTICE not in out


@pytest.mark.asyncio
async def test_by_situation_schema_requires_season(client_session) -> None:
    # 상황 도구는 season 이 필수 + enum 3종(널 없음)이어야 한다
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_situation")
    assert "season" in tool.inputSchema.get("required", [])
    prop = tool.inputSchema["properties"]["season"]
    assert set(prop.get("enum", [])) == {"봄가을", "여름", "겨울"}


@pytest.mark.asyncio
async def test_by_style_gender_filter_returns_only_that_gender(
    gender_db, client_session
) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style",
            {"style": "모던", "n": 5, "gender": "여성"},
        )
    text = res.content[0].text
    assert "https://img/gf1.jpg" in text
    assert "https://img/gm1.jpg" not in text
    assert "https://img/gm2.jpg" not in text


@pytest.mark.asyncio
async def test_by_style_omitted_gender_returns_all(
    gender_db, client_session
) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "모던", "n": 5}
        )
    text = res.content[0].text
    assert text.count("![코디]") == 3


@pytest.mark.asyncio
async def test_by_style_schema_advertises_gender_enum_not_required(
    client_session,
) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_style")
    prop = tool.inputSchema["properties"]["gender"]
    assert set(prop.get("enum", [])) == {"남성", "여성", None}
    assert "gender" not in tool.inputSchema.get("required", [])


@pytest.mark.asyncio
async def test_by_situation_schema_advertises_gender_enum_not_required(
    client_session,
) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_situation")
    prop = tool.inputSchema["properties"]["gender"]
    assert set(prop.get("enum", [])) == {"남성", "여성", None}
    assert "gender" not in tool.inputSchema.get("required", [])


def test_real_db_fit_distribution() -> None:
    """AI 생성 이미지 서빙 DB(1,742행, 계절 배타 배정)의 파생 fit 분포 가드.

    각 outfit 은 정확히 하나의 계절에만 배정되므로 세 `>=1` 카운트의 합
    (582+497+663)이 전체 행 수 1,742 와 일치한다.
    """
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

    assert counts("summer_fit") == (582, 547)
    assert counts("winter_fit") == (497, 441)
    assert counts("springfall_fit") == (663, 663)
    conn.close()
