"""상의 색 → 어울리는 하의 추천 도구 (recommend_bottoms).

color_rules.harmony(보색·톤온톤·무채색)로 어울리는 색을 정한 뒤, clothing_items
(개별 의류)에서 그 색의 하의를 무작위로 골라 어울림 순으로 낸다. 색은 사용자가 직접
주거나 extract_color 로 뽑은 값을 넘기면 된다(이미지 입력 경로와 독립).
"""

from __future__ import annotations

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from playmcp_server.db.color_rules import NAMED_COLORS, harmony
from playmcp_server.db.repository import get_repository

_COLORS = sorted(NAMED_COLORS)
_HTYPE_KR = {"neutral": "무채색", "tone": "톤온톤", "complementary": "보색"}


def register_tools(mcp: FastMCP) -> None:
    """하의 추천 도구를 등록한다."""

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
        n: int = 3,
    ) -> str:
        """Recommends bottoms that match a top color for TPO Coach(티피오 코치).

        Uses rule-based color harmony (neutral/tone-on-tone/complementary) to pick
        matching colors, then returns bottoms of those colors from the clothing set,
        ordered by harmony. Pass the top's dominant color (from the user or from
        extract_color). Optionally filter by gender.

        Args:
            top_color: Top's dominant color, one of the 16 supported Korean colors.
            gender: '남성' or '여성' to filter; empty = both.
            n: Number of bottoms to recommend (clamped 1-10, default 3).

        Returns:
            Markdown listing recommended bottoms (color, category, harmony type).
        """
        if top_color not in NAMED_COLORS:
            return (
                f"알 수 없는 색: {top_color}. "
                f"가능한 색: {', '.join(_COLORS)}"
            )
        limit = max(1, min(10, n))
        pairs = harmony(top_color)
        htype = {c: h for c, h, _ in pairs}
        # 다양성: 무채색 1 · 톤온톤 · 보색 · 나머지 무채색 순으로 섞는다
        # (무채색이 최고점이라 그대로 두면 검정만 나오므로 포인트색을 앞으로).
        neu = [c for c, h, _ in pairs if h == "neutral"]
        tone = [c for c, h, _ in pairs if h == "tone"]
        comp = [c for c, h, _ in pairs if h == "complementary"]
        colors = neu[:1] + tone + comp + neu[1:]
        items = get_repository().find_bottoms(
            colors, gender=gender or None, limit=limit
        )
        if not items:
            return "어울리는 하의를 찾지 못했습니다. 다른 색으로 시도해 보세요."

        head = f"**{top_color}** 상의에 어울리는 하의 추천"
        lines = [head, ""]
        shown_image = False
        for i, it in enumerate(items, 1):
            kind = _HTYPE_KR.get(htype.get(it.color or "", ""), "")
            sub = it.subcategory or "하의"
            tag = f" ({kind})" if kind else ""
            line = f"{i}. {it.color} {sub}{tag}"
            if it.image_url and it.image_url.startswith("http"):
                line += f"\n   ![하의]({it.image_url})"
                shown_image = True
            lines.append(line)
        if shown_image:
            # AI 기본법 표시 요건. recommend.py 의 코디 고지와 문구 통일.
            lines += ["", "※ 하의 이미지는 모두 AI로 생성된 이미지입니다."]
        return "\n".join(lines)
