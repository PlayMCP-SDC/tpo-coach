"""상의·아우터 매니페스트 행 → top_items 파생 규칙 검증(순수 헬퍼만)."""

import pytest
from scripts.build_items_manifest import COLORS, iter_rows

from playmcp_server.db import build_top_items as bti


def _mrow(color: str, variant: str, filename: str) -> dict:
    return {"filename": filename, "color": color, "variant": variant}


def test_top_tshirt_long_is_spring_fall() -> None:
    row = bti.build_row(
        "top",
        {"filename": "top_tshirt_black_long.png", "type": "tshirt",
         "color": "검정", "variant": "long"},
        now="2026-01-01T00:00:00+00:00",
    )
    assert row["id"] == "top_tshirt_black_long"
    assert row["category"] == "top"
    assert row["subcategory"] == "tshirt"
    assert row["color"] == "검정"
    assert row["variant"] == "long"
    assert row["gender"] == "공용"
    assert row["season"] == "spring_fall"
    assert row["image_url"] == (
        "https://pub-7c064d244eba466f91a26ad935d358ff.r2.dev/items/"
        "top_tshirt_black_long.webp"
    )


@pytest.mark.parametrize("variant", ["short", "sleeveless"])
def test_top_short_or_sleeveless_is_summer(variant: str) -> None:
    row = bti.build_row(
        "top",
        {"filename": f"top_tshirt_black_{variant}.png", "type": "tshirt",
         "color": "검정", "variant": variant},
        now="now",
    )
    assert row["season"] == "summer"


def test_top_hoodie_long_is_spring_fall() -> None:
    row = bti.build_row(
        "top",
        {"filename": "top_hoodie_black_long.png", "type": "hoodie",
         "color": "검정", "variant": "long"},
        now="now",
    )
    assert row["season"] == "spring_fall"


def test_top_knit_long_is_winter() -> None:
    row = bti.build_row(
        "top",
        {"filename": "top_knit_black_long.png", "type": "knit",
         "color": "검정", "variant": "long"},
        now="now",
    )
    assert row["season"] == "winter"


@pytest.mark.parametrize("subcategory", ["padding", "coat"])
def test_outer_padding_coat_is_winter(subcategory: str) -> None:
    row = bti.build_row(
        "outer",
        {"filename": f"outer_{subcategory}_black_normal.png", "type": subcategory,
         "color": "검정", "variant": "normal"},
        now="now",
    )
    assert row["season"] == "winter"


@pytest.mark.parametrize(
    "subcategory", ["cardigan", "jacket", "jumper", "zipup", "vest"]
)
def test_outer_others_are_spring_fall(subcategory: str) -> None:
    row = bti.build_row(
        "outer",
        {"filename": f"outer_{subcategory}_black_normal.png", "type": subcategory,
         "color": "검정", "variant": "normal"},
        now="now",
    )
    assert row["season"] == "spring_fall"


@pytest.mark.parametrize("subcategory", ["blouse", "bratop", "top"])
def test_female_only_subcategories(subcategory: str) -> None:
    variant = "sleeveless" if subcategory in ("top", "bratop") else "long"
    row = bti.build_row(
        "top",
        {"filename": f"top_{subcategory}_black_{variant}.png", "type": subcategory,
         "color": "검정", "variant": variant},
        now="now",
    )
    assert row["gender"] == "여성"


@pytest.mark.parametrize(
    "subcategory", ["tshirt", "shirt", "knit", "hoodie", "coat", "cardigan",
                    "padding", "jacket", "jumper", "zipup", "vest"]
)
def test_unisex_subcategories(subcategory: str) -> None:
    part = "top" if subcategory in ("tshirt", "shirt", "knit", "hoodie") else "outer"
    variant = "long" if part == "top" else "normal"
    row = bti.build_row(
        part,
        {"filename": f"{part}_{subcategory}_black_{variant}.png", "type": subcategory,
         "color": "검정", "variant": variant},
        now="now",
    )
    assert row["gender"] == "공용"


def test_all_16_colors_flow_through_unmodified() -> None:
    for ko, _en, _slug in COLORS:
        row = bti.build_row(
            "top",
            {"filename": "top_tshirt_x_long.png", "type": "tshirt",
             "color": ko, "variant": "long"},
            now="now",
        )
        assert row["color"] == ko


def test_iter_rows_counts() -> None:
    assert len(iter_rows("top")) == 160
    assert len(iter_rows("outer")) == 160


def test_build_category_split_is_160_160(tmp_path) -> None:
    dest = tmp_path / "items_top.db"
    loaded = bti.build(dest)
    assert loaded == 320

    import sqlite3

    conn = sqlite3.connect(dest)
    try:
        counts = dict(
            conn.execute("SELECT category, COUNT(*) FROM top_items GROUP BY category")
        )
    finally:
        conn.close()
    assert counts == {"top": 160, "outer": 160}
