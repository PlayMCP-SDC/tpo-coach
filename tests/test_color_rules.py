"""색 어휘·16색 관계 표 검증."""

import pytest

from playmcp_server.db import color_rules
from playmcp_server.tools import color


def test_named_colors_match_extractor() -> None:
    """색 태그소니는 extract_color(_NAMED) 어휘와 정확히 일치해야 한다."""
    names = {n for n, *_ in color._NAMED}
    assert color_rules.NAMED_COLORS == names


def test_buckets_returns_five_keys_in_order() -> None:
    result = color_rules.buckets("남색")
    assert list(result.keys()) == list(color_rules.BUCKET_ORDER)


def test_buckets_neutral_always_includes_black_white_gray() -> None:
    result = color_rules.buckets("남색")
    assert set(result["neutral"]) == {"검정", "흰색", "회색"}


def test_buckets_tone_is_self() -> None:
    result = color_rules.buckets("남색")
    assert result["tone"] == ("남색",)


def test_buckets_complementary() -> None:
    result = color_rules.buckets("남색")
    assert result["complementary"] == ("주황",)


def test_buckets_analogous_for_blue() -> None:
    result = color_rules.buckets("파랑")
    assert set(result["analogous"]) == {"하늘색", "청록", "보라"}


def test_buckets_basic_for_blue() -> None:
    result = color_rules.buckets("파랑")
    assert set(result["basic"]) == {"남색", "카키", "베이지", "갈색"}


def test_buckets_neutral_base_has_empty_analogous_and_complementary() -> None:
    """무채색 기준 행은 유사색·보색 셀이 비어 있다(문서 표 참조)."""
    result = color_rules.buckets("검정")
    assert result["analogous"] == ()
    assert result["complementary"] == ()


def test_buckets_neutral_base_pairs_with_basics() -> None:
    result = color_rules.buckets("검정")
    assert set(result["basic"]) == {"남색", "카키", "베이지", "갈색"}


def test_buckets_unknown_color_raises() -> None:
    with pytest.raises(ValueError):
        color_rules.buckets("형광연두")


def test_relations_cover_all_named_colors_as_rows() -> None:
    assert set(color_rules.RELATIONS) == color_rules.NAMED_COLORS


def test_relations_only_reference_known_colors() -> None:
    for base, row in color_rules.RELATIONS.items():
        for bucket_name in color_rules.BUCKET_ORDER:
            for c in row[bucket_name]:
                assert c in color_rules.NAMED_COLORS, f"{base}.{bucket_name}: {c}"


def test_relations_no_color_in_two_buckets_of_same_row() -> None:
    for base, row in color_rules.RELATIONS.items():
        seen: set[str] = set()
        for bucket_name in color_rules.BUCKET_ORDER:
            colors = row[bucket_name]
            assert seen.isdisjoint(colors), f"{base}: 중복 색 {set(colors) & seen}"
            seen.update(colors)
