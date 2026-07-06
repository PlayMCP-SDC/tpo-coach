"""색 기반 상의↔하의 추천 도구 (recommend_bottoms · recommend_tops).

color_rules.buckets() 로 기준색의 5개 버킷(무채색·톤온톤·유사색·보색·베이직)을
조회한 뒤, 각 버킷의 색으로 반대편 카탈로그(clothing_items)를 독립적으로 조회해
버킷별로 묶어서 낸다. 버킷 사이에 후보를 채워 넣지 않으며, 후보가 없는 버킷은
"조건에 맞는 상품 없음"으로 표시한다(설계: docs/color-recommendation-buckets.md).
색은 사용자가 직접 주거나 extract_color 로 뽑은 값을 넘기면 된다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from playmcp_server.db.color_rules import BUCKET_ORDER, NAMED_COLORS, buckets
from playmcp_server.db.repository import get_repository
from playmcp_server.db.season import resolve_season
from playmcp_server.models import ClothingItem

_COLORS = sorted(NAMED_COLORS)
# enum·설명 공용 단일 출처 (recommend.py 의 _SEASON_LIST 와 동일)
_SEASON_LIST = ["봄가을", "여름", "겨울"]

_BUCKET_LABEL: dict[str, str] = {
    "neutral": "무채색",
    "tone": "톤온톤",
    "analogous": "유사색",
    "complementary": "보색",
    "basic": "베이직",
}

_SEASON_FIELD = Annotated[
    str | None,
    Field(
        description=(
            "Optional Korean season to hard-filter by. Choose ONLY from: "
            + ", ".join(_SEASON_LIST)
            + ". If omitted, the server defaults to the current season "
            "in Korea (KST)."
        ),
        json_schema_extra={"enum": [*_SEASON_LIST, None]},
    ),
]


def _format_items(
    items: list[ClothingItem], *, kind_label: str
) -> tuple[list[str], bool]:
    """의류 목록 하나를 번호 매긴 마크다운 줄로 만든다. (줄 목록, 이미지 렌더 여부)."""
    lines: list[str] = []
    shown_image = False
    for i, it in enumerate(items, 1):
        sub = it.subcategory or kind_label
        line = f"{i}. {it.color} {sub}"
        if it.image_url and it.image_url.startswith("http"):
            line += f"\n   ![{kind_label}]({it.image_url})"
            shown_image = True
        lines.append(line)
    return lines, shown_image


def _recommend_by_color(
    base_color: str,
    *,
    gender: str,
    season: str,
    kind_label: str,
    find_opposite: Callable[..., list[ClothingItem]],
) -> str:
    """공통 로직: 기준색 → 5버킷 → 버킷별 독립 조회 → 버킷별 마크다운.

    버킷마다 색상별 대표 1점씩만 노출한다(그 색이 반대편 카탈로그에 실제로
    존재하고 gender·season 필터를 통과할 때). 추천 개수는 버킷의 색 구성이 정한다.

    Args:
        base_color: 기준 색(상의색이면 하의를 찾고, 하의색이면 상의를 찾는다).
        gender: '남성'|'여성' 또는 빈 문자열(필터 없음).
        season: 확정된 한국어 계절(봄가을|여름|겨울) — 하드 필터.
        kind_label: 결과로 보여줄 의류 종류 한글 라벨('하의'|'상의').
        find_opposite: repository.find_bottoms 또는 find_tops (색 목록 → 아이템).
    """
    all_buckets = buckets(base_color)
    seen_ids: set[str] = set()
    shown_image = False
    any_items = False
    sections: list[str] = []
    for key in BUCKET_ORDER:
        colors = all_buckets[key]
        label = _BUCKET_LABEL[key]
        items: list[ClothingItem] = []
        if colors:
            # 버킷의 색 수만큼 요청 → 색별 라운드로빈. 색당 대표 1점만 남긴다.
            candidates = find_opposite(
                list(colors), gender=gender or None, season=season, limit=len(colors)
            )
            used_colors: set[str] = set()
            for it in candidates:
                if it.id in seen_ids or (it.color in used_colors):
                    continue
                seen_ids.add(it.id)
                used_colors.add(it.color or "")
                items.append(it)
        if items:
            any_items = True
            lines, img = _format_items(items, kind_label=kind_label)
            shown_image = shown_image or img
            sections.append(f"**{label}**\n" + "\n".join(lines))
        else:
            sections.append(f"**{label}**\n조건에 맞는 상품 없음")

    if not any_items:
        return f"어울리는 {kind_label}를 찾지 못했습니다. 다른 색으로 시도해 보세요."

    src_label = "하의" if kind_label == "상의" else "상의"
    head = f"**{base_color}** {src_label}에 어울리는 {kind_label} 추천"
    lines = [head, "", *[s for section in sections for s in (section, "")]]
    if lines and lines[-1] == "":
        lines.pop()
    if shown_image:
        lines += ["", f"**※ 위 {kind_label} 이미지는 모두 AI로 생성된 이미지입니다.**"]
    return "\n".join(lines)


def register_tools(mcp: FastMCP) -> None:
    """상의↔하의 색 기반 추천 도구 2개를 등록한다."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Recommend matching bottoms by top color",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=False,  # 무작위 표본 — 매 호출 결과 다름
            openWorldHint=False,  # 로컬 DB·규칙, 외부 호출 없음
        )
    )
    def recommend_bottoms(
        top_color: Annotated[
            str,
            Field(
                description="상의 대표색. 아래 16색 중 하나: " + ", ".join(_COLORS),
                json_schema_extra={"enum": _COLORS},
            ),
        ],
        gender: str = "",
        season: _SEASON_FIELD = None,
    ) -> str:
        """Recommends bottoms that match a top color for TPO Coach(티피오 코치).

        Looks up the fixed 16-color relation table (neutral/tone-on-tone/
        analogous/complementary/basic buckets) for the given top color, then
        independently fetches bottoms of each bucket's colors from the clothing
        catalog and returns them grouped by bucket, showing one representative
        item per available color in each bucket. Buckets are never backfilled
        from one another; an empty bucket is shown as such. Pass the top's
        dominant color as one of the 16 supported colors: if you can see the
        image directly, decide the color yourself and pass it here; otherwise
        call extract_color first. Optionally filter by gender and season.

        Args:
            top_color: Top's dominant color, one of the 16 supported Korean colors.
            gender: '남성' or '여성' to filter; empty = both.
            season: Optional Korean season, one of 봄가을·여름·겨울.
                Defaults to the current season in Korea when omitted.

        Returns:
            Markdown listing recommended bottoms grouped by color-harmony bucket.
        """
        if top_color not in NAMED_COLORS:
            return f"알 수 없는 색: {top_color}. 가능한 색: {', '.join(_COLORS)}"
        return _recommend_by_color(
            top_color,
            gender=gender,
            season=resolve_season(season),
            kind_label="하의",
            find_opposite=get_repository().find_bottoms,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Recommend matching tops by bottom color",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=False,  # 무작위 표본 — 매 호출 결과 다름
            openWorldHint=False,  # 로컬 DB·규칙, 외부 호출 없음
        )
    )
    def recommend_tops(
        bottom_color: Annotated[
            str,
            Field(
                description="하의 대표색. 아래 16색 중 하나: " + ", ".join(_COLORS),
                json_schema_extra={"enum": _COLORS},
            ),
        ],
        gender: str = "",
        season: _SEASON_FIELD = None,
    ) -> str:
        """Recommends tops that match a bottom color for TPO Coach(티피오 코치).

        Looks up the same fixed 16-color relation table used by recommend_bottoms
        (neutral/tone-on-tone/analogous/complementary/basic buckets) for the given
        bottom color, then independently fetches tops of each bucket's colors from
        the clothing catalog and returns them grouped by bucket, showing one
        representative item per available color in each bucket. Buckets are never
        backfilled from one another; an empty bucket is shown as such. Pass the
        bottom's dominant color as one of the 16 supported colors: if you can see
        the image directly, decide the color yourself and pass it here; otherwise
        call extract_color first. Optionally filter by gender and season.

        Args:
            bottom_color: Bottom's dominant color, one of the 16 supported
                Korean colors.
            gender: '남성' or '여성' to filter; empty = both.
            season: Optional Korean season, one of 봄가을·여름·겨울.
                Defaults to the current season in Korea when omitted.

        Returns:
            Markdown listing recommended tops grouped by color-harmony bucket.
        """
        if bottom_color not in NAMED_COLORS:
            return f"알 수 없는 색: {bottom_color}. 가능한 색: {', '.join(_COLORS)}"
        return _recommend_by_color(
            bottom_color,
            gender=gender,
            season=resolve_season(season),
            kind_label="상의",
            find_opposite=get_repository().find_tops,
        )
