"""스타일 → 대표색 매핑 검증 (어휘 정합성 강제)."""

from playmcp_server.db import style_colors as sc
from playmcp_server.db.color_rules import NAMED_COLORS
from playmcp_server.db.vocab import STYLES


def test_covers_all_23_styles() -> None:
    # vocab.STYLES 23종을 모두 덮는다 (스타일 추가 시 매핑 누락 방지)
    assert set(sc.STYLE_ACCENT_COLORS) == set(STYLES)


def test_values_are_valid_16_colors() -> None:
    # 모든 대표색은 우리 16색(color_rules) 중 하나
    for style, colors in sc.STYLE_ACCENT_COLORS.items():
        assert colors, f"{style}: 대표색 비어있음"
        extra = set(colors) - NAMED_COLORS
        assert not extra, f"{style}: 16색 밖 값 {extra}"


def test_accent_colors_lookup() -> None:
    assert sc.accent_colors("레트로")[0] == "주황"
    assert sc.accent_colors("없는스타일") == []
    # 반환값은 사본 — 내부 상태 변형 방지
    got = sc.accent_colors("모던")
    got.append("가짜색")
    assert "가짜색" not in sc.STYLE_ACCENT_COLORS["모던"]
