"""계절 규칙 단일 출처 — 결정 체인과 하드 필터 SQL 조각.

resolve_season: 명시 파라미터 > 현재 월(KST) 로 계절을 항상 확정한다.
season_where: 한 부위라도 계절 금지 조건에 걸리면 코디 전체 제외. 그래서
'유지' 조건은 각 배제 조건의 부정을 AND 로 결합한다. 배제형 규칙에서
NULL/결측 값은 통과(제외하지 않음). 예외: 겨울의 포함형 조건은 양성
근거(아우터 또는 보온 상의·원피스)를 요구한다 — 관련 라벨이 전부 결측인
코디는 겨울 부적합으로 취급. 규칙 근거·매핑표: docs/idea/weather_role.md
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo

SEASONS: frozenset[str] = frozenset({"봄가을", "여름", "겨울"})


def _kst() -> tzinfo:
    """Asia/Seoul. tzdata 미설치 환경이면 UTC+9 고정 오프셋 폴백."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("Asia/Seoul")
    except Exception:
        return timezone(timedelta(hours=9))


_KST = _kst()
_SUMMER_MONTHS = frozenset({6, 7, 8})
_WINTER_MONTHS = frozenset({11, 12, 1, 2})


def _season_for_month(month: int) -> str:
    if month in _SUMMER_MONTHS:
        return "여름"
    if month in _WINTER_MONTHS:
        return "겨울"
    return "봄가을"


def resolve_season(explicit: str | None, now: datetime | None = None) -> str:
    """계절 결정: 유효한 명시값 > 현재 월(KST) 기본값.

    미지원 문자열은 무시하고 월 기본값으로 폴백한다. now 는 테스트 주입용.
    """
    if explicit in SEASONS:
        return explicit
    moment = now if now is not None else datetime.now(_KST)
    return _season_for_month(moment.month)


# 보온등급 컬럼(전 부위) / 소매기장 컬럼(하의 제외).
_WARMTH_COLS = ("top_warmth", "bottom_warmth", "outer_warmth", "dress_warmth")
_SLEEVE_COLS = ("top_sleeve", "outer_sleeve", "dress_sleeve")


def _ne(col: str, value: str) -> tuple[str, list[str]]:
    """col 이 value 가 아님(또는 NULL). 배제조건 col=value 의 부정."""
    return f"({col} IS NULL OR {col} <> ?)", [value]


def _not_in(col: str, values: tuple[str, ...]) -> tuple[str, list[str]]:
    """col 이 values 중 아무것도 아님(또는 NULL)."""
    ph = ",".join("?" * len(values))
    return f"({col} IS NULL OR {col} NOT IN ({ph}))", list(values)


def season_where(season: str) -> tuple[str, list[str]]:
    """계절 → (유지조건 SQL 조각, params). 미지원 계절이면 ('', [])."""
    clauses: list[str] = []
    params: list[str] = []

    def add(pair: tuple[str, list[str]]) -> None:
        clauses.append(pair[0])
        params.extend(pair[1])

    if season == "여름":
        for c in _WARMTH_COLS:
            add(_ne(c, "따뜻"))
        # 아우터 포함 코디 전면 제외 (기존 코트·패딩 규칙을 포섭)
        clauses.append("outer_category IS NULL")
        add(_ne("bottom_length", "맥시"))
        add(_ne("dress_length", "맥시"))
        add(_ne("top_sleeve", "긴팔"))
        add(_ne("dress_sleeve", "긴팔"))
        add(_not_in("top_category", ("니트웨어", "후드티")))
    elif season == "겨울":
        for c in _WARMTH_COLS:
            add(_ne(c, "시원"))
        for c in _SLEEVE_COLS:
            add(_not_in(c, ("민소매", "반팔", "캡")))
        add(_not_in("bottom_length", ("미니", "미디", "니렝스")))
        add(_not_in("dress_length", ("미니", "미디", "니렝스")))
        add(_ne("top_category", "브라탑"))
        # (v3) 포함형: 아우터 또는 보온 상의·원피스 필수 — 양성 근거 요구.
        clauses.append(
            "(outer_category IS NOT NULL OR top_warmth = '따뜻' "
            "OR top_category IN ('니트웨어','후드티') "
            "OR dress_warmth = '따뜻')"
        )
    elif season == "봄가을":
        add(_ne("outer_category", "패딩"))
        # (v3) 퍼·무스탕 아우터 제외 — 소재는 쉼표 결합 다중값이라 LIKE 매칭.
        # 통제 어휘 25종 중 '퍼'/'무스탕'을 부분 문자열로 갖는 다른 소재 없음.
        clauses.append(
            "(outer_material IS NULL OR (outer_material NOT LIKE '%퍼%' "
            "AND outer_material NOT LIKE '%무스탕%'))"
        )
    else:
        return "", []
    return " AND ".join(clauses), params


# --- 소프트 선호(가중 랜덤 정렬) — 설계 §8 ---
# 정렬키 = 정규화랜덤(0~1) − _SOFT_BIAS × 선호점수. 값이 작을수록 앞(선호 우선).
_SOFT_BIAS: float = 0.85

# SQLite RANDOM() 은 부호있는 int64. 부호비트를 마스킹해 [0,1) 로 정규화.
_RAND01 = "((RANDOM() & 9223372036854775807) / 9223372036854775807.0)"


def _summer_score() -> str:
    """여름 선호점수: 상의·원피스 소매가 반팔·민소매·캡이면 1.0, 아니면 0.0."""
    return (
        "CASE WHEN top_sleeve IN ('반팔','민소매','캡') "
        "OR dress_sleeve IN ('반팔','민소매','캡') THEN 1.0 ELSE 0.0 END"
    )


def _winter_score() -> str:
    """겨울 선호점수: 따뜻 아우터 1.0 > 일반 아우터·보온 상의·원피스 0.5."""
    return (
        "CASE WHEN outer_warmth = '따뜻' "
        "OR outer_category IN ('코트','패딩') THEN 1.0 "
        "WHEN outer_category IS NOT NULL OR top_warmth = '따뜻' "
        "OR top_category IN ('니트웨어','후드티') "
        "OR dress_warmth = '따뜻' THEN 0.5 ELSE 0.0 END"
    )


def season_order_by(season: str) -> tuple[str, list[float]]:
    """계절 → (ORDER BY 키 식, params). 여름/겨울만 가중, 그 외는 ('', [])(랜덤)."""
    if season == "여름":
        score = _summer_score()
    elif season == "겨울":
        score = _winter_score()
    else:
        return "", []
    return f"{_RAND01} - ? * ({score})", [_SOFT_BIAS]
