"""recommend_bottoms 도구 동작 검증 (in-memory MCP 세션)."""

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
def bottoms_db(tmp_path, monkeypatch):
    """파랑 상의 버킷의 하의(검정=무채색·파랑=톤온톤·주황=보색)를 담은 임시 DB."""
    db = tmp_path / "items.db"
    _seed(
        db,
        [
            ("t1", "n", "top", "남성", "파랑", "셔츠", None),  # 상의 — 안 나와야 함
            ("bk", "n", "bottom", "남성", "검정", "팬츠", None),  # 무채색
            ("bl", "n", "bottom", "여성", "파랑", "청바지", None),  # 톤온톤
            ("og", "n", "bottom", "공용", "주황", "팬츠", None),  # 보색
        ],
    )
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.fixture
def empty_bottoms_db(tmp_path, monkeypatch):
    """하의가 하나도 없는 DB (no-match 경로용)."""
    db = tmp_path / "items.db"
    _seed(db, [("t1", "n", "top", "남성", "파랑", "셔츠", None)])
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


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
    # '여성' → 여성(파랑) + 공용(주황) 만, 남성 전용 검정 하의는 제외
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "gender": "여성"}
        )
    text = res.content[0].text
    assert "파랑" in text and "주황" in text
    # 무채색 버킷은 후보가 없어 빈 버킷 문구, 검정 색상 자체는 등장하면 안 됨
    assert "검정" not in text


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
    db = tmp_path / "items.db"
    _seed(db, [
        ("bk", "n", "bottom", "남성", "검정", "팬츠", None),
    ])
    conn = sqlite3.connect(db)
    conn.execute(
        "UPDATE clothing_items SET image_url='https://cdn/items/bottom_팬츠_black.webp'"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    try:
        async with client_session() as client:
            res = await client.call_tool("recommend_bottoms", {"top_color": "파랑"})
        text = res.content[0].text
        assert "![하의]" in text            # 이미지 렌더됨
        assert "AI로 생성된 이미지" in text   # AI 기본법 고지(코디와 문구 통일)
    finally:
        repository.reset_repository()
