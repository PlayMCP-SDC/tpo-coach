"""recommend_bottoms 도구 동작 검증 (in-memory MCP 세션)."""

import sqlite3

import pytest

from playmcp_server.db import repository, schema
from playmcp_server.db.color_rules import NAMED_COLORS

_ICOLS = "id,name,category,gender,color,subcategory,deleted_at"
_ICOLS_SEASON = "id,name,category,gender,color,subcategory,season,deleted_at"


def _seed(db, rows) -> None:
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?)", rows
    )
    conn.commit()
    conn.close()


def _seed_seasonal(db, rows) -> None:
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS_SEASON}) VALUES (?,?,?,?,?,?,?,?)", rows
    )
    conn.commit()
    conn.close()


@pytest.fixture
def bottoms_db(tmp_path, monkeypatch):
    """파랑 상의 버킷의 하의(검정=무채색·파랑=톤온톤·주황=보색)를 담은 임시 DB.

    season 필터가 항상 적용되므로(기본값=현재 계절) 결정적 테스트를 위해
    모든 행을 '봄가을'로 시딩하고, 호출부에서도 season='봄가을' 을 명시한다.
    """
    db = tmp_path / "items.db"
    sf = "spring_fall"
    _seed_seasonal(
        db,
        [
            ("t1", "n", "top", "남성", "파랑", "셔츠", sf, None),  # 상의 — 안 나와야 함
            ("bk", "n", "bottom", "남성", "검정", "팬츠", sf, None),  # 무채색
            ("bl", "n", "bottom", "여성", "파랑", "청바지", sf, None),  # 톤온톤
            ("og", "n", "bottom", "공용", "주황", "팬츠", sf, None),  # 보색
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
    row = ("t1", "n", "top", "남성", "파랑", "셔츠", "spring_fall", None)
    _seed_seasonal(db, [row])
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_recommend_lists_harmonized_bottoms(bottoms_db, client_session) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "season": "봄가을"}
        )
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
        res = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "season": "봄가을"}
        )
    text = res.content[0].text
    assert "어울리는 하의를 찾지 못했습니다" in text


@pytest.mark.asyncio
async def test_recommend_gender_filter(bottoms_db, client_session) -> None:
    # '여성' → 여성(파랑) + 공용(주황) 만, 남성 전용 검정 하의는 제외
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_bottoms",
            {"top_color": "파랑", "gender": "여성", "season": "봄가을"},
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


@pytest.fixture
def seasonal_bottoms_db(tmp_path, monkeypatch):
    """검정 하의가 계절별로 나뉜 DB(season 필터 검증용, 파랑 상의 무채색 버킷)."""
    db = tmp_path / "items.db"
    _seed_seasonal(
        db,
        [
            # id, name, category, gender, color, subcategory, season, deleted_at
            ("bk_su", "n", "bottom", "남성", "검정", "반바지", "summer", None),
            ("bk_wi", "n", "bottom", "남성", "검정", "패딩바지", "winter", None),
        ],
    )
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_recommend_bottoms_filters_by_season(
    seasonal_bottoms_db, client_session
) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "season": "여름"}
        )
    text = res.content[0].text
    assert "반바지" in text
    assert "패딩바지" not in text


@pytest.mark.asyncio
async def test_recommend_bottoms_season_no_match_renders_gracefully(
    seasonal_bottoms_db, client_session
) -> None:
    # 봄가을엔 매칭 하의가 없어도 버킷 구조는 정상적으로 렌더돼야 함
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_bottoms", {"top_color": "파랑", "season": "봄가을"}
        )
    text = res.content[0].text
    assert "어울리는 하의를 찾지 못했습니다" in text


@pytest.fixture
def seasonal_tops_db(tmp_path, monkeypatch):
    """흰색 상의가 계절별로 나뉜 DB(season 필터 검증용, 검정 하의 무채색 버킷)."""
    db = tmp_path / "items.db"
    _seed_seasonal(
        db,
        [
            ("t_su", "n", "top", "여성", "흰색", "반팔티", "summer", None),
            ("t_wi", "n", "top", "여성", "흰색", "니트", "winter", None),
        ],
    )
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_recommend_tops_filters_by_season(
    seasonal_tops_db, client_session
) -> None:
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_tops", {"bottom_color": "검정", "season": "겨울"}
        )
    text = res.content[0].text
    assert "니트" in text
    assert "반팔티" not in text


@pytest.mark.asyncio
async def test_recommend_bottoms_schema_advertises_season_enum(client_session) -> None:
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_bottoms")
    enum = tool.inputSchema["properties"]["season"].get("enum", [])
    assert set(enum) == {"봄가을", "여름", "겨울", None}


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
        "UPDATE clothing_items SET "
        "image_url='https://cdn/items/bottom_팬츠_black.webp', season='spring_fall'"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    try:
        async with client_session() as client:
            res = await client.call_tool(
                "recommend_bottoms", {"top_color": "파랑", "season": "봄가을"}
            )
        text = res.content[0].text
        assert "![하의]" in text            # 이미지 렌더됨
        assert "AI로 생성된 이미지" in text   # AI 기본법 고지(코디와 문구 통일)
    finally:
        repository.reset_repository()
