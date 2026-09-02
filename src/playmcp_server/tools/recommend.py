"""셋업(코디) 추천 도구 — 스타일/상황 기반 무작위 N건 추천.

DB 의 K-Fashion 셋업을 style 로 무작위 표본 추출해 이미지 URL 마크다운으로 낸다.
상황→스타일 매핑은 우리가 두지 않고 docstring 으로 호출 LLM 에 위임한다.
"""

from __future__ import annotations

from itertools import zip_longest
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from playmcp_server.db.repository import get_repository
from playmcp_server.db.season import resolve_season
from playmcp_server.db.vocab import STYLES
from playmcp_server.models import Outfit

_N_MIN = 1
_N_MAX = 10
_N_DEFAULT = 3

# AI 기본법 표시 요건: 코디를 1건 이상 반환할 때만 응답 끝에 덧붙인다.
# 굵게(볼드) 처리 — 클라이언트 LLM 이 응답을 재구성할 때 부가 안내로 오인해
# 누락하지 않도록, 본문 콘텐츠로 인식되게 강조한다.
_AI_NOTICE = "**※ 위 코디 이미지는 모두 AI로 생성된 이미지입니다.**"


def _clamp_n(n: int) -> int:
    """추천 개수를 [1, 10] 범위로 보정한다."""
    return max(_N_MIN, min(_N_MAX, n))


_STYLE_LIST = sorted(STYLES)  # 23종 — 설명·스키마·안내 공용 단일 출처
_SEASON_LIST = ["봄가을", "여름", "겨울"]  # enum·설명 공용 단일 출처
_GENDER_LIST = ["남성", "여성"]  # enum·설명 공용 단일 출처

_GENDER_FIELD = Annotated[
    str | None,
    Field(
        description=(
            "Optional Korean gender to hard-filter by. Choose ONLY from: "
            + ", ".join(_GENDER_LIST)
            + ". Pass this ONLY when the user has stated their gender or it is "
            "clearly implied by the situation. Omit it to recommend for both "
            "genders."
        ),
        json_schema_extra={"enum": [*_GENDER_LIST, None]},
    ),
]


def _normalize_styles(styles: list[str]) -> list[str]:
    """중복 제거(순서 보존) 후 STYLES 에 있는 유효 스타일만 남긴다."""
    seen: set[str] = set()
    out: list[str] = []
    for s in styles:
        if s in STYLES and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _no_valid_styles_msg(styles: list[str]) -> str:
    """유효 스타일이 하나도 없을 때 안내(입력 echo + 유효 목록)."""
    shown = ", ".join(styles) if styles else "(없음)"
    return (
        f"지원하는 스타일이 없습니다 (입력: {shown}). "
        f"가능한 스타일: {', '.join(_STYLE_LIST)}"
    )


def _interleave(pools: list[list[Outfit]]) -> list[Outfit]:
    """스타일별 풀을 라운드로빈으로 인터리브한다(각 풀 1개씩 우선, None 제외)."""
    return [o for group in zip_longest(*pools) for o in group if o is not None]


def _part(label: str, category: str | None, length: str | None) -> str | None:
    if not category:
        return None
    return f"{label} {category}" + (f"({length})" if length else "")


def _format_outfit(o: Outfit) -> str:
    """셋업 1건을 이미지 URL 마크다운 블록으로 만든다."""
    parts = [
        p
        for p in (
            _part("상의", o.top_category, o.top_length),
            _part("하의", o.bottom_category, o.bottom_length),
            _part("아우터", o.outer_category, o.outer_length),
            _part("원피스", o.dress_category, o.dress_length),
        )
        if p
    ]
    style_line = o.style + (f" / {o.substyle}" if o.substyle else "")
    return "\n".join(
        [
            f"![코디]({o.image_url})",
            f"- 스타일: {style_line}",
            f"- 구성: {' · '.join(parts) if parts else '정보 없음'}",
        ]
    )


def _recommend(
    styles: list[str],
    n: int,
    *,
    title: str,
    label_styles: bool,
    season: str | None = None,
    gender: str | None = None,
) -> str:
    """styles 정규화 → 계절 확정 → 스타일별 표본 → 라운드로빈 → 마크다운.

    season 은 resolve_season 으로 항상 확정된다(유효 명시값 > 현재 월 KST).
    gender 는 '남성'|'여성' 일 때만 필터로 넘어간다(그 외엔 필터 없음).
    유효 스타일이 하나도 없으면 안내 문자열을 돌려준다(추천 안 함).
    풀이 부족하면 채우지 않고 적게 반환하며 안내 한 줄을 덧붙인다.
    label_styles=True 면 실제 결과에 등장한 스타일들만 머리말에 덧붙인다.
    """
    valid = _normalize_styles(styles)
    if not valid:
        return _no_valid_styles_msg(styles)
    k = _clamp_n(n)
    season = resolve_season(season)
    repo = get_repository()
    pools = [
        repo.sample_outfits(style=s, n=k, season=season, gender=gender)
        for s in valid
    ]
    outfits = _interleave(pools)[:k]
    if not outfits:
        msg = "해당 조건의 코디를 찾지 못했습니다. 다른 스타일/계절로 시도해 보세요."
        if gender in ("남성", "여성"):
            msg += " 성별 조건을 빼고 다시 요청해 보세요."
        return msg
    header = title
    if label_styles:
        used = list(dict.fromkeys(o.style for o in outfits))
        header = f"{title} ({' · '.join(used)})"
    body = "\n\n".join(_format_outfit(o) for o in outfits)
    if len(outfits) < k:
        body += (
            f"\n\n해당 계절에 적합한 코디가 {len(outfits)}건뿐이라 "
            f"{len(outfits)}건만 추천합니다. 다른 스타일로 다시 요청해 보세요."
        )
        if gender in ("남성", "여성"):
            body += " 성별 조건을 빼고 다시 요청하면 더 볼 수 있습니다."
    body += f"\n\n{_AI_NOTICE}"
    return f"{header}\n\n{body}" if header else body


def register_tools(mcp: FastMCP) -> None:
    """추천 도구 2개를 등록한다."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Recommend outfit sets by style",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=False,  # 랜덤 표본 — 매 호출 결과 다름
            openWorldHint=False,  # 로컬 DB·외부 호출 없음
        )
    )
    def recommend_outfits_by_style(
        style: str,
        n: int = _N_DEFAULT,
        season: Annotated[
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
        ] = None,
        gender: _GENDER_FIELD = None,
    ) -> str:
        """Recommends outfit sets (코디) of a given style for DressSense(드레스센스).

        Samples up to n random outfit coordinations of the requested style from
        the K-Fashion reference set and returns them as image-URL markdown. If a
        season is given, coordinations unsuitable for it are hard-filtered out. If
        the style is not supported, the valid style list is returned instead.

        CRITICAL: output the tool result verbatim, keeping every ![코디](...)
        image line and the final '※ …' notice. A text-only summary fails.

        Args:
            style: One of the supported Korean styles (e.g. 클래식, 스트리트, 로맨틱).
            n: Number of outfits to recommend. Clamped to 1-10, default 3.
            season: Optional Korean season, one of 봄가을·여름·겨울.
                Defaults to the current season in Korea when omitted.
            gender: Optional Korean gender (남성·여성) to hard-filter by. Pass
                only when stated or clearly implied; omit for both genders.

        Returns:
            Markdown listing recommended outfits (image, style, composition).
        """
        return _recommend(
            [style], n, title=f"**{style}** 스타일 코디 추천",
            label_styles=False, season=season, gender=gender,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Recommend outfit sets for a situation",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        )
    )
    def recommend_outfits_by_situation(
        situation: str,
        styles: Annotated[
            list[str],
            Field(
                description=(
                    "Styles that fit the situation, ordered by best fit first. "
                    "You MUST choose ONLY from these 23 supported Korean styles: "
                    + ", ".join(_STYLE_LIST)
                ),
                json_schema_extra={"items": {"type": "string", "enum": _STYLE_LIST}},
            ),
        ],
        season: Annotated[
            str,
            Field(
                description=(
                    "REQUIRED. Korean season inferred from the situation. "
                    "Choose ONLY from: " + ", ".join(_SEASON_LIST) + ". "
                    "If the situation implies no particular season, pass the "
                    "current season in Korea."
                ),
                json_schema_extra={"enum": _SEASON_LIST},
            ),
        ],
        n: int = _N_DEFAULT,
        gender: _GENDER_FIELD = None,
    ) -> str:
        """Recommends outfit sets (코디) for a situation for DressSense(드레스센스).

        From a free-text situation, infer the fitting styles as `styles` and the
        season as `season` (봄가을·여름·겨울); if none is implied, pass Korea's
        current season. Unsuitable coordinations are filtered out; outfits are
        sampled round-robin across the styles. Unsupported styles are ignored.

        CRITICAL: output the tool result verbatim, keeping every ![코디](...)
        image line and the final '※ …' notice. A text-only summary fails.

        Args:
            situation: User's situation in free text (e.g. "여름 소개팅"). Echoed only.
            styles: Supported styles fitting the situation, best fit first (1개 이상).
            season: REQUIRED Korean season (봄가을·여름·겨울) to hard-filter by.
            n: Number of outfits to recommend. Clamped to 1-10, default 3.
            gender: Optional Korean gender (남성·여성) to hard-filter by. Pass
                only when stated or clearly implied; omit for both genders.

        Returns:
            Markdown: situation/styles heading + recommended outfits across styles.
        """
        title = f"**{situation}**에 어울리는 코디 추천"
        return _recommend(
            styles, n, title=title, label_styles=True, season=season,
            gender=gender,
        )
