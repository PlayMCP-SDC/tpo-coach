"""서빙 DB 의 clothing_items.image_url 을 생성 이미지 URL 로 갱신."""

import sqlite3

import pytest

from playmcp_server.db import apply_item_images, schema

_ICOLS = "id,name,category,gender,color,subcategory,image_url,deleted_at"


@pytest.fixture
def conn() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    schema.init_schema(c)
    c.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?,?)",
        [
            ("b1", "n", "bottom", "여성", "검정", "pants", "b1.jpg", None),
            # b2 는 b1 과 같은 조합(검정 pants)
            ("b2", "n", "bottom", "남성", "검정", "pants", "b2.jpg", None),
            # b3 는 이미지 없음
            ("b3", "n", "bottom", "여성", "파랑", "skirt", "b3.jpg", None),
        ],
    )
    c.commit()
    return c


def test_apply_updates_only_present_combos(conn, tmp_path) -> None:
    # 검정 pants 이미지만 존재
    items = tmp_path / "items"
    items.mkdir()
    (items / "bottom_pants_black.png").write_bytes(b"x")

    n = apply_item_images.apply(conn, tmp_path, "https://cdn.example")
    assert n == 2  # b1, b2 (같은 조합)

    urls = dict(conn.execute("SELECT id, image_url FROM clothing_items"))
    assert urls["b1"] == "https://cdn.example/items/bottom_pants_black.webp"
    assert urls["b2"] == "https://cdn.example/items/bottom_pants_black.webp"
    assert urls["b3"] == "b3.jpg"  # 이미지 없음 → 원본 키 유지
