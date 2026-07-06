"""recommend_tops 도구 동작 검증 (in-memory MCP 세션). test_bottoms.py 의 반대 방향."""

import sqlite3

import pytest

from playmcp_server.db import repository, schema
from playmcp_server.db.color_rules import NAMED_COLORS

_ICOLS = "id,name,category,gender,color,subcategory,deleted_at"


def _seed(db, rows) -> None:
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?)", rows
    )
    conn.commit()
    conn.close()


@pytest.fixture
def tops_db(tmp_path, monkeypatch):
    """파랑 하의 버킷의 상의(검정=무채색·파랑=톤온톤·주황=보색)를 담은 임시 DB."""
    db = tmp_path / "items.db"
    _seed(
        db,
        [
            ("b1", "n", "bottom", "남성", "파랑", "청바지", None),  # 하의 — 제외
            ("bk", "n", "top", "남성", "검정", "셔츠", None),  # 무채색
            ("bl", "n", "top", "여성", "파랑", "티셔츠", None),  # 톤온톤
            ("og", "n", "top", "공용", "주황", "니트", None),  # 보색
        ],
    )
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.fixture
def empty_tops_db(tmp_path, monkeypatch):
    """상의가 하나도 없는 DB (no-match 경로용)."""
    db = tmp_path / "items.db"
    _seed(db, [("b1", "n", "bottom", "남성", "파랑", "청바지", None)])
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_recommend_lists_harmonized_tops(tops_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_tops", {"bottom_color": "파랑"}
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
            "recommend_tops", {"bottom_color": "파랑", "gender": "여성"}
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
    db = tmp_path / "items.db"
    _seed(db, [
        ("bk", "n", "top", "남성", "검정", "셔츠", None),
    ])
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE clothing_items SET image_url='https://cdn/items/top_셔츠_black.webp'"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    try:
        async with client_session() as client:
            res = await client.call_tool("recommend_tops", {"bottom_color": "파랑"})
        text = res.content[0].text
        assert "![상의]" in text
        assert "AI로 생성된 이미지" in text
    finally:
        repository.reset_repository()
