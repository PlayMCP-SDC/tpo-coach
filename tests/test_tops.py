"""recommend_tops 도구 동작 검증 (in-memory MCP 세션). test_bottoms.py 의 반대 방향.

독립 상의/아우터 카탈로그(items_top.db / top_items) 를 대상으로 한다.
"""

import sqlite3

import pytest

from playmcp_server.db import top_repository
from playmcp_server.db.build_top_items import init_schema
from playmcp_server.db.color_rules import NAMED_COLORS

_TCOLS = (
    "id,category,subcategory,color,variant,gender,season,image_url,source,"
    "created_at,updated_at,deleted_at"
)


def _row(
    id_: str, *, category: str, subcategory: str, color: str, gender: str,
    image_url: str = "", season: str = "spring_fall",
) -> tuple:
    return (
        id_, category, subcategory, color, "long", gender, season,
        image_url, "items-gen", "2026-07-01T00:00:00", "2026-07-01T00:00:00", None,
    )


def _seed(db, rows) -> None:
    conn = sqlite3.connect(db)
    init_schema(conn)
    conn.executemany(
        f"INSERT INTO top_items ({_TCOLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows
    )
    conn.commit()
    conn.close()


@pytest.fixture
def tops_db(tmp_path, monkeypatch):
    """파랑 하의 버킷의 상의(검정=무채색·파랑=톤온톤·주황=보색)를 담은 임시 DB."""
    db = tmp_path / "items_top.db"
    _seed(
        db,
        [
            _row("bk", category="top", subcategory="shirt", color="검정",
                 gender="남성"),  # 무채색
            _row("bl", category="top", subcategory="tshirt", color="파랑",
                 gender="여성"),  # 톤온톤
            _row("og", category="outer", subcategory="cardigan", color="주황",
                 gender="공용"),  # 보색
        ],
    )
    monkeypatch.setenv("TOP_DB_PATH", str(db))
    top_repository.reset_top_repository()
    yield
    top_repository.reset_top_repository()


@pytest.fixture
def empty_tops_db(tmp_path, monkeypatch):
    """상의가 하나도 없는 DB (no-match 경로용)."""
    db = tmp_path / "items_top.db"
    _seed(db, [])
    monkeypatch.setenv("TOP_DB_PATH", str(db))
    top_repository.reset_top_repository()
    yield
    top_repository.reset_top_repository()


@pytest.mark.asyncio
async def test_recommend_lists_harmonized_tops(tops_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_tops", {"bottom_color": "파랑", "season": "봄가을"}
        )
    text = res.content[0].text
    assert "**파랑** 하의에 어울리는 상의 추천" in text
    assert "검정" in text and "파랑" in text and "주황" in text
    assert "**무채색**" in text and "**톤온톤**" in text and "**보색**" in text
    assert "**유사색**" in text and "**베이직**" in text
    assert "조건에 맞는 상품 없음" in text


@pytest.mark.asyncio
async def test_recommend_tops_unknown_color_guides(tops_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool("recommend_tops", {"bottom_color": "마젠타"})
    text = res.content[0].text
    assert "알 수 없는 색" in text
    assert "파랑" in text


@pytest.mark.asyncio
async def test_recommend_tops_no_match_message(empty_tops_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool("recommend_tops", {"bottom_color": "파랑"})
    text = res.content[0].text
    assert "어울리는 상의를 찾지 못했습니다" in text


@pytest.mark.asyncio
async def test_recommend_tops_gender_filter(tops_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_tops",
            {"bottom_color": "파랑", "gender": "여성", "season": "봄가을"},
        )
    text = res.content[0].text
    assert "파랑" in text and "주황" in text
    assert "검정" not in text


@pytest.mark.asyncio
async def test_recommend_tops_honest_annotations(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    anno = next(t for t in tools if t.name == "recommend_tops").annotations
    assert anno.readOnlyHint is True
    assert anno.destructiveHint is False
    assert anno.openWorldHint is False
    assert anno.idempotentHint is False


@pytest.mark.asyncio
async def test_recommend_tops_schema_advertises_color_enum(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_tops")
    enum = tool.inputSchema["properties"]["bottom_color"].get("enum", [])
    assert set(enum) == set(NAMED_COLORS)


@pytest.mark.asyncio
async def test_recommend_tops_shows_ai_image_disclosure(tmp_path, monkeypatch,
                                                         client_session) -> None:
    db = tmp_path / "items_top.db"
    _seed(db, [
        _row(
            "bk", category="top", subcategory="shirt", color="검정", gender="공용",
            image_url="https://cdn/items/top_shirt_black.webp", season="summer",
        ),
    ])
    monkeypatch.setenv("TOP_DB_PATH", str(db))
    top_repository.reset_top_repository()
    try:
        async with client_session() as client:
            res = await client.call_tool(
                "recommend_tops", {"bottom_color": "파랑", "season": "여름"}
            )
        text = res.content[0].text
        assert "![상의]" in text
        assert "AI로 생성된 이미지" in text
    finally:
        top_repository.reset_top_repository()


@pytest.fixture
def season_tops_db(tmp_path, monkeypatch):
    """파랑 하의 버킷의 무채색(검정=여름)·보색(주황=겨울) 상의 DB.

    season 필터 e2e 검증용.
    """
    db = tmp_path / "items_top.db"
    _seed(
        db,
        [
            _row("bk-summer", category="top", subcategory="tshirt", color="검정",
                 gender="공용", image_url="https://cdn/items/bk_short.webp",
                 season="summer"),
            _row("og-winter", category="outer", subcategory="padding", color="주황",
                 gender="공용", image_url="https://cdn/items/og_long.webp",
                 season="winter"),
        ],
    )
    monkeypatch.setenv("TOP_DB_PATH", str(db))
    top_repository.reset_top_repository()
    yield
    top_repository.reset_top_repository()


@pytest.mark.asyncio
async def test_recommend_tops_season_filter_narrows_results(
    season_tops_db, client_session
) -> None:
    async with client_session() as client:
        summer = await client.call_tool(
            "recommend_tops", {"bottom_color": "파랑", "season": "여름"}
        )
        winter = await client.call_tool(
            "recommend_tops", {"bottom_color": "파랑", "season": "겨울"}
        )
    summer_text = summer.content[0].text
    winter_text = winter.content[0].text
    assert "bk_short" in summer_text and "og_long" not in summer_text
    assert "og_long" in winter_text and "bk_short" not in winter_text
