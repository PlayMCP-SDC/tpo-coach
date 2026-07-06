"""색 어휘와 16색 관계 표(방향 없음).

색 태그소니는 tools/color.py 의 extract_color 가 내는 한글 색 이름과 일치한다
(test_named_colors_match_extractor 가 강제). 어울림은 점수·랭킹이 아니라
`docs/color-recommendation-buckets.md` 의 16색 관계 표를 그대로 조회해 5개
버킷(무채색·톤온톤·유사색·보색·베이직)으로 낸다. 관계 표는 방향이 없다 —
상의→하의든 하의→상의든 같은 표를 쓰며, 반대편 카탈로그 존재 여부는 조회
단계(repository/tools)에서 따로 필터링한다.
"""

from __future__ import annotations

# extract_color(_NAMED) 와 동일한 16색. 동기화는 테스트가 강제한다.
NAMED_COLORS: frozenset[str] = frozenset(
    {
        "검정", "흰색", "회색", "남색", "파랑", "하늘색", "청록", "초록",
        "카키", "노랑", "주황", "빨강", "분홍", "보라", "갈색", "베이지",
    }
)

# 버킷 순서(고정): 무채색 → 톤온톤 → 유사색 → 보색 → 베이직.
BUCKET_ORDER: tuple[str, ...] = (
    "neutral", "tone", "analogous", "complementary", "basic",
)

# docs/color-recommendation-buckets.md 의 "16색 색 관계 표(방향 없음)" 를
# 정확히 그대로 옮긴 것. 이 표를 고치려면 반드시 그 문서도 함께 갱신한다.
RELATIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "검정": {
        "neutral": ("흰색", "회색"),
        "tone": ("검정",),
        "analogous": (),
        "complementary": (),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "흰색": {
        "neutral": ("검정", "회색"),
        "tone": ("흰색",),
        "analogous": (),
        "complementary": (),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "회색": {
        "neutral": ("검정", "흰색"),
        "tone": ("회색",),
        "analogous": (),
        "complementary": (),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "남색": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("남색",),
        "analogous": ("파랑", "하늘색", "보라"),
        "complementary": ("주황",),
        "basic": ("카키", "베이지", "갈색"),
    },
    "파랑": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("파랑",),
        "analogous": ("하늘색", "청록", "보라"),
        "complementary": ("주황",),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "하늘색": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("하늘색",),
        "analogous": ("파랑", "청록"),
        "complementary": ("주황",),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "청록": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("청록",),
        "analogous": ("하늘색", "파랑", "초록"),
        "complementary": ("빨강",),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "초록": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("초록",),
        "analogous": ("청록", "노랑", "카키"),
        "complementary": ("빨강", "분홍"),
        "basic": ("남색", "베이지", "갈색"),
    },
    "카키": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("카키",),
        "analogous": ("초록", "노랑", "갈색", "베이지"),
        "complementary": ("보라",),
        "basic": ("남색",),
    },
    "노랑": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("노랑",),
        "analogous": ("초록", "주황", "카키"),
        "complementary": ("보라",),
        "basic": ("남색", "베이지", "갈색"),
    },
    "주황": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("주황",),
        "analogous": ("노랑", "빨강", "갈색"),
        "complementary": ("파랑", "남색"),
        "basic": ("카키", "베이지"),
    },
    "빨강": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("빨강",),
        "analogous": ("주황", "분홍"),
        "complementary": ("청록", "초록"),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "분홍": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("분홍",),
        "analogous": ("빨강", "보라"),
        "complementary": ("초록",),
        "basic": ("남색", "카키", "베이지", "갈색"),
    },
    "보라": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("보라",),
        "analogous": ("파랑", "남색", "분홍"),
        "complementary": ("노랑",),
        "basic": ("카키", "베이지", "갈색"),
    },
    "갈색": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("갈색",),
        "analogous": ("베이지", "주황", "카키"),
        "complementary": ("파랑", "하늘색"),
        "basic": ("남색",),
    },
    "베이지": {
        "neutral": ("검정", "흰색", "회색"),
        "tone": ("베이지",),
        "analogous": ("카키", "노랑", "갈색"),
        "complementary": ("남색", "파랑"),
        "basic": (),
    },
}


def _validate_relations() -> None:
    """RELATIONS 무결성: 참조 색은 모두 NAMED_COLORS, 한 행 내 중복 없음."""
    if set(RELATIONS) != NAMED_COLORS:
        raise AssertionError("RELATIONS 의 기준색 집합이 NAMED_COLORS 와 다릅니다.")
    for base, row in RELATIONS.items():
        if set(row) != set(BUCKET_ORDER):
            raise AssertionError(f"{base}: 버킷 키가 BUCKET_ORDER 와 다릅니다.")
        seen: set[str] = set()
        for bucket_name in BUCKET_ORDER:
            colors = row[bucket_name]
            for c in colors:
                if c not in NAMED_COLORS:
                    raise AssertionError(f"{base}.{bucket_name}: 알 수 없는 색 {c}")
                if c in seen:
                    raise AssertionError(
                        f"{base}: 색 {c} 가 한 행에서 두 버킷 이상에 등장합니다."
                    )
                seen.add(c)


_validate_relations()


def buckets(base: str) -> dict[str, tuple[str, ...]]:
    """기준색의 5개 버킷(무채색·톤온톤·유사색·보색·베이직)을 조회한다.

    관계 표는 방향이 없다 — 상의 기준이든 하의 기준이든 동일한 표를 쓴다.
    반대편 카탈로그에 실제로 존재하는 색으로 걸러내는 것은 호출자(조회 단계)
    책임이다.

    Args:
        base: 기준 색 이름 (NAMED_COLORS 중 하나).

    Returns:
        BUCKET_ORDER 순서의 키를 갖는 dict. 각 값은 색 이름 튜플(빈 튜플 가능).

    Raises:
        ValueError: base 가 NAMED_COLORS 에 없을 때.
    """
    if base not in NAMED_COLORS:
        raise ValueError(
            f"알 수 없는 색: {base}. 가능한 색: {sorted(NAMED_COLORS)}"
        )
    row = RELATIONS[base]
    return {name: row[name] for name in BUCKET_ORDER}
