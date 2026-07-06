"""recommend_bottoms 도구 동작 검증 (in-memory MCP 세션).

독립 하의 카탈로그(items_bottom.db / bottom_items) 를 대상으로 한다 —
recommend_tops(K-Fashion clothing_items) 와는 별도 저장소.
"""

import sqlite3

import pytest

from playmcp_server.db import bottom_repository
from playmcp_server.db.build_bottom_items import init_schema
from playmcp_server.db.color_rules import NAMED_COLORS

_BCOLS = (
    "id,category,subcategory,color,length,gender,seasons,image_url,source,"
    "created_at,updated_at,deleted_at"
)


def _row(
    id_: str, *, subcategory: str, color: str, gender: str, image_url: str = "",
    seasons: str = ",봄가을,",
) -> tuple:
    return (
        id_, "bottom", subcategory, color, "미디", gender, seasons,
        image_url, "items-gen", "2026-07-01T00:00:00", "2026-07-01T00:00:00", None,
    )


def _seed(db, rows) -> None:
    conn = sqlite3.connect(db)
    init_schema(conn)
    conn.executemany(
        f"INSERT INTO bottom_items ({_BCOLS}) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()


@pytest.fixture
def bottoms_db(tmp_path, monkeypatch):
    """파랑 상의 버킷의 하의(검정=무채색·파랑=톤온톤·주황=보색)를 담은 임시 DB."""
    db = tmp_path / "items_bottom.db"
    _seed(
        db,
        [
            _row("bk", subcategory="pants", color="검정", gender="공용"),  # 무채색
            _row("bl", subcategory="skirt", color="파랑", gender="여성"),  # 톤온톤
            _row("og", subcategory="pants", color="주황", gender="공용"),  # 보색
        ],
    )
    monkeypatch.setenv("BOTTOM_DB_PATH", str(db))
    bottom_repository.reset_bottom_repository()
    yield
    bottom_repository.reset_bottom_repository()


@pytest.fixture
def empty_bottoms_db(tmp_path, monkeypatch):
    """하의가 하나도 없는 DB (no-match 경로용)."""
    db = tmp_path / "items_bottom.db"
    _seed(db, [])
    monkeypatch.setenv("BOTTOM_DB_PATH", str(db))
    bottom_repository.reset_bottom_repository()
    yield
    bottom_repository.reset_bottom_repository()


@pytest.mark.asyncio
async def test_recommend_lists_harmonized_bottoms(bottoms_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool("recommend_bottoms", {"top_color": "파랑"})
    text = res.content[0].text
    assert "**파랑** 상의에 어울리는 하의 추천" in text
    # 검정(무채색)·파랑(톤온톤)·주황(보색) 하의가 모두 추천돼야 함
    assert "검정" in text and "파랑" in text and "주황" in text
    # 버킷 라벨이 그룹핑되어 표시돼야 함
    assert "**무채색**" in text and "**톤온톤**" in text and "**보색**" in text
    # 파랑엔 유사색·베이직 후보 색이 카탈로그에 없으므로 빈 버킷 문구가 나와야 함
    assert "**유사색**" in text and "**베이직**" in text
    assert "조건에 맞는 상품 없음" in text


@pytest.mark.asyncio
async def test_recommend_unknown_color_guides(bottoms_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool("recommend_bottoms", {"top_color": "마젠타"})
    text = res.content[0].text
    assert "알 수 없는 색" in text
    assert "파랑" in text  # 가능한 색 목록 안내


@pytest.mark.asyncio
async def test_recommend_no_match_message(empty_bottoms_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool("recommend_bottoms", {"top_color": "파랑"})
    text = res.content[0].text
    assert "어울리는 하의를 찾지 못했습니다" in text


@pytest.mark.asyncio
async def test_recommend_gender_filter(bottoms_db, client_session) -> None:
    # '남성' → 공용(검정·주황) 만, 여성 전용 스커트(파랑)는 제외
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "gender": "남성"}
        )
    text = res.content[0].text
    assert "검정" in text and "주황" in text
    # 파랑 여성 스커트는 성별 필터로 제외돼 목록에 없음 (헤더에만 파랑 1회)
    assert text.count("파랑") == 1


@pytest.fixture
def season_bottoms_db(tmp_path, monkeypatch):
    """파랑 상의 버킷의 무채색(검정=숏)·보색(주황=롱) 하의 DB — season 필터 e2e용.

    검정은 여름/봄가을만, 주황은 봄가을/겨울만 지원하도록 seasons 를 나눠
    season='여름' → 검정만, season='겨울' → 주황만, 무필터 → 둘 다 나오는지 검증한다.
    """
    db = tmp_path / "items_bottom.db"
    _seed(
        db,
        [
            _row("bk-short", subcategory="shorts", color="검정", gender="공용",
                 image_url="https://cdn/items/bk_short.webp",
                 seasons=",여름,봄가을,"),
            _row("og-long", subcategory="pants", color="주황", gender="공용",
                 image_url="https://cdn/items/og_long.webp",
                 seasons=",봄가을,겨울,"),
        ],
    )
    monkeypatch.setenv("BOTTOM_DB_PATH", str(db))
    bottom_repository.reset_bottom_repository()
    yield
    bottom_repository.reset_bottom_repository()


@pytest.mark.asyncio
async def test_recommend_bottoms_season_filter_narrows_results(
    season_bottoms_db, client_session
) -> None:
    async with client_session() as client:
        summer = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "season": "여름"}
        )
        winter = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "season": "겨울"}
        )
        no_filter = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑"}
        )
    summer_text = summer.content[0].text
    winter_text = winter.content[0].text
    no_filter_text = no_filter.content[0].text
    assert "bk_short" in summer_text and "og_long" not in summer_text
    assert "og_long" in winter_text and "bk_short" not in winter_text
    assert "bk_short" in no_filter_text and "og_long" in no_filter_text


@pytest.mark.asyncio
async def test_recommend_bottoms_honest_annotations(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    anno = next(t for t in tools if t.name == "recommend_bottoms").annotations
    assert anno.readOnlyHint is True
    assert anno.destructiveHint is False
    assert anno.openWorldHint is False
    assert anno.idempotentHint is False  # 무작위 표본 — 매 호출 결과 다름


@pytest.mark.asyncio
async def test_recommend_bottoms_schema_advertises_color_enum(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_bottoms")
    enum = tool.inputSchema["properties"]["top_color"].get("enum", [])
    assert set(enum) == set(NAMED_COLORS)


@pytest.mark.asyncio
async def test_recommend_shows_ai_image_disclosure(tmp_path, monkeypatch,
                                                    client_session) -> None:
    # http image_url 이 있는 하의 → 이미지 렌더 → 고지문 노출
    db = tmp_path / "items_bottom.db"
    _seed(db, [
        _row(
            "bk", subcategory="pants", color="검정", gender="공용",
            image_url="https://cdn/items/bottom_pants_black.webp",
        ),
    ])
    monkeypatch.setenv("BOTTOM_DB_PATH", str(db))
    bottom_repository.reset_bottom_repository()
    try:
        async with client_session() as client:
            res = await client.call_tool("recommend_bottoms", {"top_color": "파랑"})
        text = res.content[0].text
        assert "![하의]" in text            # 이미지 렌더됨
        assert "AI로 생성된 이미지" in text   # AI 기본법 고지(코디와 문구 통일)
    finally:
        bottom_repository.reset_bottom_repository()
