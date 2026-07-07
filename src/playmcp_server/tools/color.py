"""색상 추출 도구 — 모델 없이(Pillow) 이미지 대표 색상을 뽑아 텍스트로 반환.

비전 모델·외부 API·키가 필요 없다(완전 모델 독립, 오프라인). 결과가 텍스트라
PlayMCP 등 텍스트 전용 호스트에서도 동작한다. DressSense 가 옷의 대표 색상을
텍스트로 뽑아 스타일링 참고 정보로 제공하는 용도이며, 색상 기반 자동 추천
파이프라인으로 이어지지는 않는다(추천은 `recommend_outfits_by_style` /
`recommend_outfits_by_situation` 등 스타일 기반 흐름을 따른다).
"""

from __future__ import annotations

import io
from urllib.parse import urlparse

from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from playmcp_server.web.upload import get_image_bytes, resolve_public_base

_NO_UPLOAD_SUPPORT = (
    "이 환경에선 사진 업로드가 지원되지 않습니다. 옷의 대표색을 16색 중 하나로 "
    "직접 알려주세요."
)

_NOT_FOUND = (
    "이미지를 찾을 수 없습니다(만료되었거나 잘못된 링크). 다시 업로드해 주세요."
)

# 흔한 의류 색상 (이름, R, G, B) — 추출 색을 가장 가까운 이름으로 매핑
_NAMED: list[tuple[str, int, int, int]] = [
    ("검정", 0, 0, 0),
    ("흰색", 255, 255, 255),
    ("회색", 128, 128, 128),
    ("남색", 25, 35, 75),
    ("파랑", 30, 80, 200),
    ("하늘색", 120, 180, 230),
    ("청록", 0, 140, 140),
    ("초록", 40, 140, 60),
    ("카키", 110, 110, 70),
    ("노랑", 230, 200, 60),
    ("주황", 230, 130, 40),
    ("빨강", 200, 40, 40),
    ("분홍", 230, 150, 175),
    ("보라", 130, 70, 160),
    ("갈색", 110, 70, 45),
    ("베이지", 225, 210, 180),
]


def _name_of(r: int, g: int, b: int) -> str:
    """RGB 를 가장 가까운 의류 색 이름으로."""

    def dist(c: tuple[str, int, int, int]) -> int:
        return (r - c[1]) ** 2 + (g - c[2]) ** 2 + (b - c[3]) ** 2

    return min(_NAMED, key=dist)[0]


# 배경 판정: 추출 색이 테두리 색과 이 거리(제곱) 이내면 배경으로 본다.
# 약 28/채널 — JPEG 압축 노이즈는 흡수, 뚜렷이 다른 의상색은 보존.
_BG_DIST = 2400


def _rgb_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _background_colors(
    img: object, band_ratio: float = 0.08
) -> list[tuple[int, int, int]]:
    """이미지 테두리(가장자리 띠)를 표본으로 배경 후보 색을 추정한다.

    의상 사진은 대개 옷이 가운데에 있으므로, 바깥 테두리 픽셀을 배경으로 본다.
    테두리 픽셀을 양자화해 비중이 큰(테두리의 15%+) 색만 배경으로 채택한다.
    """
    from PIL import Image

    w, h = img.size
    band = max(1, int(min(w, h) * band_ratio))
    px = img.load()
    border: list[tuple[int, int, int]] = []
    for y in range(h):
        edge_row = y < band or y >= h - band
        for x in range(w):
            if edge_row or x < band or x >= w - band:
                border.append(px[x, y])
    if not border:
        return []
    strip = Image.new("RGB", (len(border), 1))
    strip.putdata(border)
    bq = strip.quantize(colors=3, method=Image.Quantize.MEDIANCUT)
    palette = bq.getpalette() or []
    counts = bq.getcolors() or []
    total = sum(c for c, _ in counts) or 1
    bgs: list[tuple[int, int, int]] = []
    for count, idx in counts:
        if count / total >= 0.15:
            r, g, b = palette[idx * 3 : idx * 3 + 3]
            bgs.append((r, g, b))
    return bgs


def extract_colors(data: bytes, n: int = 5) -> list[tuple[str, str, float]]:
    """대표 색상을 (hex, 이름, 비율) 목록으로 비율 내림차순 반환.

    테두리 색을 배경으로 추정해 제외하므로, 배경이 아닌 '의상' 색이 우선된다.
    배경 제외 후 남는 색이 없으면(단색·배경뿐인 이미지) 전체 결과로 폴백한다.
    """
    from PIL import Image

    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((128, 128))  # 속도용 축소

    bgs = _background_colors(img)
    # 배경이 일부를 먹으므로 클러스터를 넉넉히 잡아 의상 색 여지를 남긴다.
    q = img.quantize(colors=n + 3, method=Image.Quantize.MEDIANCUT)
    palette = q.getpalette() or []
    counts = q.getcolors() or []

    everything: list[tuple[int, tuple[int, int, int]]] = [
        (count, (palette[idx * 3], palette[idx * 3 + 1], palette[idx * 3 + 2]))
        for count, idx in sorted(counts, reverse=True)
    ]
    fg = [(c, rgb) for c, rgb in everything
          if not any(_rgb_dist(rgb, bg) <= _BG_DIST for bg in bgs)]

    # 전부 배경으로 분류되면(단색·배경뿐) 배경 제외를 포기하고 전체를 쓴다.
    kept = fg or everything
    kept_total = sum(c for c, _ in kept) or 1

    out: list[tuple[str, str, float]] = []
    for count, (r, g, b) in kept[:n]:
        out.append((f"#{r:02X}{g:02X}{b:02X}", _name_of(r, g, b), count / kept_total))
    return out


def merge_by_name(
    colors: list[tuple[str, str, float]],
) -> list[tuple[str, float]]:
    """extract_colors() 결과를 색 이름별로 병합한다.

    같은 16색 이름을 가진 클러스터들의 비율을 합산해 이름당 한 항목으로 만들고,
    합산 비율 내림차순으로 정렬한다. 이름은 이미 _name_of 가 16색으로 스냅했으므로
    (그리고 _NAMED == color_rules.NAMED_COLORS 를 테스트가 강제), 결과 이름은 항상
    16색 안이다. 따라서 대표색(첫 항목)도 항상 16색 중 하나다.

    Args:
        colors: (hex, 이름, 비율) 튜플 목록 — extract_colors() 의 반환값.

    Returns:
        (이름, 합산 비율) 목록. 비율 내림차순, 이름 중복 없음.
    """
    sums: dict[str, float] = {}
    for _hex, name, ratio in colors:
        sums[name] = sums.get(name, 0.0) + ratio
    # 삽입 순서를 유지한 채 합산 비율 내림차순으로 안정 정렬(동률이면 등장 순).
    return sorted(sums.items(), key=lambda kv: -kv[1])


def _extract_token(image_ref: str) -> str:
    """'.../i/<token>' 형태면 토큰만, 아니면 입력 자체를 토큰으로 본다."""
    path = urlparse(image_ref).path
    return path.rsplit("/", 1)[-1] if "/" in path else image_ref


def register_tools(mcp: FastMCP) -> None:
    """색상 추출 도구를 등록한다."""

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Extract clothing colors",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,  # 외부 API 호출 없음 — 로컬 계산만
        )
    )
    def extract_color(image_ref: str) -> str:
        """Extracts a clothing image's representative color for DressSense(드레스센스).

        Runs locally with no external model or API key, so it is fast and offline.
        Merges the extracted color clusters into DressSense's 16-color palette,
        names a single representative color (대표색), and lists the merged colors
        with their summed percentages. Only the 16 palette names are shown (no raw
        hex). Provide the upload reference returned by the /upload page. This tool
        is a FALLBACK for hosts that cannot directly see images: a caller that can
        see the image should instead decide the garment's dominant color itself
        (one of the 16 supported colors) and pass it straight to recommend_bottoms
        or recommend_tops, skipping this tool and the upload step.

        Args:
            image_ref: Upload reference (e.g. ".../i/abc123" or the token itself).

        Returns:
            Markdown text: the representative color plus the merged 16-color list.
        """
        data = get_image_bytes(_extract_token(image_ref))
        if data is None:
            return _NOT_FOUND
        merged = merge_by_name(extract_colors(data))
        if not merged:
            return _NOT_FOUND
        rep = merged[0][0]
        lines = [f"**대표색 (DressSense): {rep}**", "", "주요 색상:"]
        for i, (name, ratio) in enumerate(merged, 1):
            lines.append(f"{i}. {name} ({ratio * 100:.0f}%)")
        return "\n".join(lines)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Request image upload link",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,  # 외부 API 호출 없음 — 자체 업로드 페이지 링크만
        )
    )
    def request_image_upload(ctx: Context) -> str:
        """Gives the user a link to upload a garment photo, for DressSense(드레스센스).

        Use this ONLY when the calling host cannot directly see/read images
        (e.g. text-only chat hosts). It returns a markdown guide pointing the
        user to this server's /upload page, where they can upload a clothing
        photo and get back an image link; the user then pastes that link into
        the chat so it can be passed to extract_color. If the caller can
        already see the image itself, skip this tool entirely and just decide
        the garment's dominant color (one of the 16 supported colors) directly,
        passing it straight to recommend_bottoms or recommend_tops. Takes no
        user-facing arguments. If this server's public address cannot be
        determined (e.g. local stdio run with no HTTP request context), it
        returns a fallback message asking the user to state the color directly
        instead.

        Returns:
            Markdown text: either the upload link + 3-step guide, or a
            fallback message asking for the color directly.
        """
        request = None
        try:
            request = getattr(getattr(ctx, "request_context", None), "request", None)
        except Exception:
            request = None

        base = resolve_public_base(request)
        if base is None:
            return _NO_UPLOAD_SUPPORT

        return (
            "📷 **사진으로 색 알아보기**\n\n"
            f"① 아래 링크를 열어주세요: {base}/upload\n"
            "② 옷 사진을 업로드하세요\n"
            "③ 나온 링크를 이 채팅에 붙여넣어 주세요\n\n"
            "(약 10분 후 자동 만료됩니다)"
        )
