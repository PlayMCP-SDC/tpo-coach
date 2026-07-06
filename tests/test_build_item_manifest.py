"""clothing_items 제품샷 매니페스트 빌더 검증."""

import csv
import hashlib
import sqlite3

import pytest

from playmcp_server.db import build_item_manifest as bim
from playmcp_server.db import schema
from playmcp_server.db.color_rules import NAMED_COLORS


def test_color16_en_covers_exactly_named_colors() -> None:
    # 16색 단일 출처와 정확히 일치 (드리프트 방지 — 어휘 사본 회귀 가드)
    assert set(bim.COLOR16_EN) == set(NAMED_COLORS)


def test_item_key_is_ascii_and_stable() -> None:
    assert bim.item_key("bottom", "pants", "검정") == "bottom_pants_black"
    # 공백 있는 색 단어는 슬러그화
    assert bim.item_key("bottom", "skirt", "하늘색") == "bottom_skirt_sky-blue"


def test_item_prompt_mentions_color_and_garment_and_no_person() -> None:
    p = bim.item_prompt("bottom", "pants", "검정")
    assert "black" in p and "trousers" in p
    assert "no person" in p          # 사람 없음(제품샷)
    assert "white background" in p


def test_item_key_with_length_suffix() -> None:
    # 기장 있으면 접미사(short/mid/long), 없으면 생략(하위호환)
    assert bim.item_key("bottom", "pants", "검정", "롱") == "bottom_pants_black_long"
    assert bim.item_key("bottom", "skirt", "검정", "숏") == "bottom_skirt_black_short"
    assert bim.item_key("bottom", "pants", "검정", None) == "bottom_pants_black"


def test_item_prompt_with_length_phrase() -> None:
    # 종류별 자연스러운 기장 수식어
    assert "mini" in bim.item_prompt("bottom", "skirt", "빨강", "숏")
    assert "maxi" in bim.item_prompt("bottom", "skirt", "빨강", "롱")
    assert "full-length" in bim.item_prompt("bottom", "pants", "검정", "롱")


_ICOLS = "id,name,category,gender,color,subcategory,deleted_at"


@pytest.fixture
def items_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    conn.executemany(
        f"INSERT INTO clothing_items ({_ICOLS}) VALUES (?,?,?,?,?,?,?)",
        [
            # 같은 (category,subcategory,color) 조합 2건 → 1행으로 접혀야 함
            ("b1", "n", "bottom", "여성", "검정", "pants", None),
            ("b2", "n", "bottom", "남성", "검정", "pants", None),
            ("b3", "n", "bottom", "여성", "파랑", "skirt", None),
            ("t1", "n", "top", "여성", "흰색", "blouse", None),
            # color NULL → 제외
            ("x1", "n", "bottom", "여성", None, "pants", None),
            # soft-deleted → 제외
            ("d1", "n", "bottom", "여성", "빨강", "pants", "2026-07-04"),
        ],
    )
    conn.commit()
    return conn


def test_iter_rows_dedups_by_combo(items_conn) -> None:
    rows = bim.iter_manifest_rows(items_conn)
    keys = {r["filename"] for r in rows}
    # 검정 pants 는 2건→1행, 파랑 skirt, 흰색 blouse → 총 3행. NULL·삭제 제외.
    assert len(rows) == 3
    assert "items/bottom_pants_black.png" in keys
    assert "items/bottom_skirt_blue.png" in keys
    assert "items/top_blouse_white.png" in keys


def test_iter_rows_splits_by_length() -> None:
    # 같은 색·종류라도 기장이 다르면 별도 이미지 행. length NULL 은 접미사 없음.
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO clothing_items "
        "(id,name,category,gender,color,subcategory,length,deleted_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [
            ("p1", "n", "bottom", "여성", "검정", "pants", "롱", None),
            ("p2", "n", "bottom", "남성", "검정", "pants", "롱", None),  # 같은 조합
            ("p3", "n", "bottom", "여성", "검정", "pants", "숏", None),  # 기장 다름
            ("c1", "n", "outer", "여성", "검정", "coat", None, None),   # length NULL
        ],
    )
    conn.commit()
    keys = {r["filename"] for r in bim.iter_manifest_rows(conn)}
    assert "items/bottom_pants_black_long.png" in keys   # 롱 (p1·p2 접힘)
    assert "items/bottom_pants_black_short.png" in keys  # 숏 (p3, 별도)
    assert "items/outer_coat_black.png" in keys          # NULL → 접미사 없음
    assert len(keys) == 3


def test_iter_rows_category_filter(items_conn) -> None:
    rows = bim.iter_manifest_rows(items_conn, category="bottom")
    assert {r["subcategory"] for r in rows} == {"pants", "skirt"}
    assert all(r["category"] == "bottom" for r in rows)


def test_iter_rows_seed_is_stable_hash(items_conn) -> None:
    row = next(r for r in bim.iter_manifest_rows(items_conn)
               if r["filename"] == "items/bottom_pants_black.png")
    expected = int(hashlib.sha256(b"bottom_pants_black").hexdigest()[:8], 16)
    assert row["seed"] == expected


def test_build_writes_csv(items_conn, tmp_path) -> None:
    out = tmp_path / "items_manifest.csv"
    n = bim.build(items_conn, out, category="bottom")
    assert n == 2
    with open(out, encoding="utf-8", newline="") as f:
        got = list(csv.DictReader(f))
    assert {r["prompt"] for r in got}  # 프롬프트 채워짐
    assert all(r["color"] in ("검정", "파랑") for r in got)  # 한글 16색 보존
