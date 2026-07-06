"""AI-Hub 71501 라벨 → clothing_items 빌드·정규화 검증."""

import json
import sqlite3

import pytest

from playmcp_server.db import build_items, schema


def _doc(
    oid: int,
    *,
    type_: str = "04bottom_01pants",
    color: str | None = "Blue,White",
    gender: str = "MALE",
    season: str = "summer",
    name: str | None = None,
) -> dict:
    """최소 유효 71501 라벨 JSON. name 은 '..._wear_..' 로 shot=wear 를 만든다."""
    return {
        "dataset": {
            "dataset.id": oid,
            "dataset.name": name or f"1_2_3_4_wear_{oid}",
            "dataset.image_path": "./원천/x.jpg",
            "dataset.width": 100,
            "dataset.height": 200,
        },
        "metadata.model": {"metadata.model.gender": gender},
        "metadata.clothes": {
            "metadata.clothes.type": type_,
            "metadata.clothes.color": color,
            "metadata.clothes.season": season,
        },
    }


def _write(root, oid: int, **kw) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{oid}.json").write_text(
        json.dumps(_doc(oid, **kw), ensure_ascii=False), encoding="utf-8"
    )


def test_parse_type_maps_groups() -> None:
    assert build_items.parse_type("04bottom_01pants") == ("bottom", "pants")
    assert build_items.parse_type("02top_04shirt") == ("top", "shirt")
    # onepiece/jumpsuit → dress
    assert build_items.parse_type("06onepiece_01dress")[0] == "dress"
    assert build_items.parse_type("07jumpsuit_01x")[0] == "dress"


def test_normalize_length_top_categorical() -> None:
    # 상의: top_length_type crop/normal/long → 숏/미디/롱
    def clothes(v):
        return {"metadata.clothes.top_length_type": v}
    assert build_items.normalize_length(clothes("crop"), "top", "shirt") == "숏"
    assert build_items.normalize_length(clothes("normal"), "top", "vest") == "미디"
    assert build_items.normalize_length(clothes("long"), "top", "sweater") == "롱"
    assert build_items.normalize_length(clothes("null"), "top", "shirt") is None


def test_normalize_length_pants_cm() -> None:
    # 팬츠: pants_length cm — 반바지<50, 미디 50~87, 롱>=88
    def c(cm):
        return {"metadata.pants.pants_length": cm}
    assert build_items.normalize_length(c("35"), "bottom", "pants") == "숏"
    assert build_items.normalize_length(c("70"), "bottom", "pants") == "미디"
    assert build_items.normalize_length(c("91"), "bottom", "pants") == "롱"
    assert build_items.normalize_length(c("null"), "bottom", "pants") is None


def test_normalize_length_skirt_cm() -> None:
    # 스커트: skirt.length cm — 미니<45, 미디 45~70, 롱>70
    def c(cm):
        return {"metadata.skirt.length": cm}
    assert build_items.normalize_length(c("30"), "bottom", "skirt") == "숏"
    assert build_items.normalize_length(c("64"), "bottom", "skirt") == "미디"
    assert build_items.normalize_length(c("85"), "bottom", "skirt") == "롱"


def test_normalize_length_none_for_outer_and_dress() -> None:
    # 아우터·원피스는 신뢰 가능한 기장 라벨 없음 → None
    assert build_items.normalize_length({}, "outer", "coat") is None
    assert build_items.normalize_length({}, "dress", "dress") is None


def test_parse_type_outer_group() -> None:
    # 71501 실측: coat/jacket/jumper/cardigan 은 zip 이름만 '상의'고
    # type 은 이미 01outer_* group 이다 → outer 로 매핑.
    assert build_items.parse_type("01outer_01coat") == ("outer", "coat")
    assert build_items.parse_type("01outer_02jacket") == ("outer", "jacket")
    assert build_items.parse_type("01outer_03jumper") == ("outer", "jumper")
    assert build_items.parse_type("01outer_04cardigan") == ("outer", "cardigan")


def test_parse_type_onepiece_single_token() -> None:
    # 71501 실측: onepiece 는 group_sub 가 아니라 단일 토큰 + 괄호 세부.
    assert build_items.parse_type("03-1onepiece(dress)") == ("dress", "dress")
    # 원문 오타 'jumpsuite' 는 'jumpsuit' 로 정규화
    assert build_items.parse_type("03-2onepiece(jumpsuite)") == ("dress", "jumpsuit")


def test_normalize_colors_maps_and_drops_unknown() -> None:
    # 알 수 없는 토큰(Cyan)은 버리고, 순서·중복제거 유지
    assert build_items.normalize_colors("Cyan,Blue,White,blue") == ["파랑", "흰색"]
    assert build_items.normalize_colors("") == []
    assert build_items.normalize_colors(None) == []


def test_normalize_colors_71501_quirks() -> None:
    # 실측 오타 'Orenge' 는 주황으로 흡수, 'Mixed'(멀티컬러)는 의도적 미매핑
    assert build_items.normalize_colors("Orenge") == ["주황"]
    assert build_items.normalize_colors("Mixed") == []


def test_parse_item_basic() -> None:
    row = build_items.parse_item(_doc(101), now="t", url_base="https://b")
    assert row["id"] == "101"
    assert row["category"] == "bottom"
    assert row["subcategory"] == "pants"
    assert row["gender"] == "남성"
    assert row["color"] == "파랑"  # 라벨 첫 색
    assert row["colors"] == ",파랑,흰색,"
    assert row["label_color"] == "Blue,White"  # 원문 보존
    assert row["season"] == "summer"
    assert row["shot"] == "wear"
    assert row["image_url"] == "https://b/101.jpg"
    assert row["source"] == "k-fashion-71501"


def test_parse_item_unknown_gender_is_gongyong() -> None:
    row = build_items.parse_item(_doc(1, gender="OTHER"), now="t")
    assert row["gender"] == "공용"


def test_parse_item_no_color_is_none() -> None:
    row = build_items.parse_item(_doc(1, color=None), now="t")
    assert row["color"] is None and row["colors"] is None


def test_parse_item_rejects_unmapped_category() -> None:
    with pytest.raises(build_items.ParseError, match="카테고리"):
        build_items.parse_item(_doc(1, type_="99weird_01x"), now="t")


def test_build_loads_items(tmp_path) -> None:
    root = tmp_path / "labels"
    _write(root, 1)
    _write(root, 2, type_="02top_04shirt", color="Black")
    dest = tmp_path / "out.db"
    loaded, skipped = build_items.build([root], dest)
    assert (loaded, skipped) == (2, 0)
    conn = sqlite3.connect(dest)
    try:
        assert conn.execute("SELECT COUNT(*) FROM clothing_items").fetchone()[0] == 2
    finally:
        conn.close()


def test_build_loads_onepiece_end_to_end(tmp_path) -> None:
    """onepiece 단일 토큰 + Orenge 오타가 build() 전 구간을 통과하는지 가드."""
    root = tmp_path / "labels"
    _write(
        root, 1,
        type_="03-1onepiece(dress)", color="Orenge",
        name="01_sou_1_1_wear_03-1onepiece(dress)_woman",
    )
    dest = tmp_path / "out.db"
    loaded, skipped = build_items.build([root], dest)
    assert (loaded, skipped) == (1, 0)
    conn = sqlite3.connect(dest)
    try:
        row = conn.execute(
            "SELECT category, subcategory, color, shot FROM clothing_items"
        ).fetchone()
        assert row == ("dress", "dress", "주황", "wear")
    finally:
        conn.close()


def test_build_preserves_sibling_tables(tmp_path) -> None:
    """build_items 는 clothing_items 만 재적재하고, 같은 파일의 outfits·item_colors
    (다른 빌더 소유)는 보존한다."""
    dest = tmp_path / "out.db"
    conn = sqlite3.connect(dest)
    schema.init_schema(conn)
    conn.execute(
        "INSERT INTO outfits (id,image_url,style) VALUES ('o1','u/o1','모던')"
    )
    conn.execute(
        "INSERT INTO item_colors (item_id,rank,hex,name,ratio) "
        "VALUES ('x',1,'#000000','검정',1.0)"
    )
    conn.commit()
    conn.close()

    root = tmp_path / "labels"
    _write(root, 1)
    build_items.build([root], dest)

    conn = sqlite3.connect(dest)
    try:
        assert conn.execute("SELECT COUNT(*) FROM outfits").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM clothing_items").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM item_colors").fetchone()[0] == 1
    finally:
        conn.close()


def test_build_reload_replaces_items(tmp_path) -> None:
    """같은 파일에 두 번 빌드해도 clothing_items 가 누적되지 않고 교체된다(멱등)."""
    root = tmp_path / "labels"
    _write(root, 1)
    dest = tmp_path / "out.db"
    build_items.build([root], dest)
    build_items.build([root], dest)
    conn = sqlite3.connect(dest)
    try:
        assert conn.execute("SELECT COUNT(*) FROM clothing_items").fetchone()[0] == 1
    finally:
        conn.close()
