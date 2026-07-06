"""계절 결정 체인 + 소프트 선호(가중 랜덤 정렬).

resolve_season: 명시 파라미터 > 현재 월(KST) 로 계절을 항상 확정한다.
계절 적합 하드 규칙은 빌드타임에 사전계산된다 — db/season_fit.py 참고
(outfits 의 summer/winter/springfall_fit 컬럼, repository 가 필터로 사용).
이 모듈은 그 위에서 순서만 정한다: 정렬키 = 정규화랜덤(0~1) − 0.85 × 선호점수.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo

SEASONS: frozenset[str] = frozenset({"봄가을", "여름", "겨울"})

# 한글 계절 → DB 저장값(단일값). WHERE season = ? 필터에 쓴다.
SEASON_DB: dict[str, str] = {
    "봄가을": "spring_fall", "여름": "summer", "겨울": "winter",
}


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
