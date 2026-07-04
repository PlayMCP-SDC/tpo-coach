"""clothing_items 제품샷 매니페스트 빌더 검증."""

from playmcp_server.db import build_item_manifest as bim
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
