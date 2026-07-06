"""AI 생성 하의 파일명 → bottom_items 파생 규칙 검증(순수 헬퍼만)."""

import pytest

from playmcp_server.db import build_bottom_items as bbi


def test_pants_black_long() -> None:
    row = bbi.build_row("bottom_pants_black_long", now="2026-01-01T00:00:00+00:00")
    assert row["subcategory"] == "pants"
    assert row["color"] == "검정"
    assert row["length"] == "롱"
    assert row["gender"] == "공용"
    assert row["seasons"] == ",봄가을,겨울,"
    assert row["image_url"] == (
        "https://pub-15ec30a1728645b1ae95276a40c698d4.r2.dev/items/"
        "bottom_pants_black_long.webp"
    )


def test_skirt_skyblue_short() -> None:
    row = bbi.build_row("bottom_skirt_skyblue_short", now="2026-01-01T00:00:00+00:00")
    assert row["subcategory"] == "skirt"
    assert row["color"] == "하늘색"
    assert row["length"] == "숏"
    assert row["gender"] == "여성"
    assert row["seasons"] == ",여름,봄가을,"


def test_all_16_color_slugs_map_to_korean() -> None:
    expected_slugs = {
        "black", "white", "grey", "navy", "blue", "skyblue", "teal", "green",
        "khaki", "yellow", "orange", "red", "pink", "purple", "brown", "beige",
    }
    assert set(bbi.COLOR_SLUG_TO_KR.keys()) == expected_slugs
    for slug in expected_slugs:
        assert bbi.COLOR_SLUG_TO_KR[slug]


@pytest.mark.parametrize(
    ("length_slug", "expected_length", "expected_seasons"),
    [
        ("long", "롱", ",봄가을,겨울,"),
        ("mid", "미디", ",봄가을,"),
        ("short", "숏", ",여름,봄가을,"),
    ],
)
def test_season_mapping_for_all_lengths(
    length_slug: str, expected_length: str, expected_seasons: str
) -> None:
    stem = f"bottom_pants_black_{length_slug}"
    row = bbi.build_row(stem, now="2026-01-01T00:00:00+00:00")
    assert row["length"] == expected_length
    assert row["seasons"] == expected_seasons


def test_malformed_filename_is_skipped_not_crashed() -> None:
    with pytest.raises(bbi.ParseError):
        bbi.build_row("bottom_hat_black_long", now="2026-01-01T00:00:00+00:00")
    with pytest.raises(bbi.ParseError):
        bbi.parse_filename("not_a_bottom_file")
