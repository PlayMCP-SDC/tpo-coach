"""계절 적합(fit) 판정 — 빌드타임 사전계산의 단일 규칙 소스.

한 행(dict 또는 sqlite3.Row) → 계절별 적합값 0/1/2:
  0 = 부적합, 1 = 적합·1군(존재 부위의 판정 라벨 완전),
  2 = 적합·2군(결측 라벨 덕 통과 — 샘플링 후순위).
규칙 내용은 여름/겨울·봄가을 신뢰성 설계(docs/superpowers/specs/)와 동일.
부위 부재(category NULL)와 라벨 결측은 구분 불가 — 존재 부위만 검사한다.
build_db(미래 빌드)와 derive_fit(기존 DB 파생)가 공유한다.
"""

from __future__ import annotations

# 계절 → outfits 의 fit 컬럼명. repository 필터·derive·build 공용.
SEASON_FIT_COLS: dict[str, str] = {
    "여름": "summer_fit",
    "겨울": "winter_fit",
    "봄가을": "springfall_fit",
}


def _g(row, key: str):
    """dict/sqlite3.Row 공용 접근 — 누락 키는 None."""
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


# 계절별 판정 관련 라벨 — 존재 부위(category 有)만 검사 (설계 §4.1 표).
_SUMMER_LABELS: dict[str, tuple[str, ...]] = {
    "top": ("top_sleeve", "top_warmth"),
    "bottom": ("bottom_warmth", "bottom_length"),
    "dress": ("dress_sleeve", "dress_warmth", "dress_length"),
}
_WINTER_LABELS: dict[str, tuple[str, ...]] = {
    "top": ("top_sleeve", "top_warmth"),
    "bottom": ("bottom_warmth", "bottom_length"),
    "outer": ("outer_sleeve", "outer_warmth"),
    "dress": ("dress_sleeve", "dress_warmth", "dress_length"),
}
_SPRINGFALL_LABELS: dict[str, tuple[str, ...]] = {
    "outer": ("outer_material",),
}


def _tier(row, labels: dict[str, tuple[str, ...]]) -> int:
    """적합 판정된 행의 1군/2군: 존재 부위의 관련 라벨이 결측이면 2군."""
    for part, cols in labels.items():
        if _g(row, f"{part}_category") is None:
            continue
        if any(_g(row, c) is None for c in cols):
            return 2
    return 1


def summer_fit(row) -> int:
    """여름: 따뜻·아우터 전면·맥시·긴팔·니트/후드 제외 (배제형, NULL 통과)."""
    if _g(row, "outer_category") is not None:
        return 0
    for c in ("top_warmth", "bottom_warmth", "dress_warmth"):
        if _g(row, c) == "따뜻":
            return 0
    if _g(row, "bottom_length") == "맥시" or _g(row, "dress_length") == "맥시":
        return 0
    if _g(row, "top_sleeve") == "긴팔" or _g(row, "dress_sleeve") == "긴팔":
        return 0
    if _g(row, "top_category") in ("니트웨어", "후드티"):
        return 0
    return _tier(row, _SUMMER_LABELS)


def winter_fit(row) -> int:
    """겨울: 배제형(시원·민소매류·미니류·브라탑) + 포함형(양성 근거 요구)."""
    for c in ("top_warmth", "bottom_warmth", "outer_warmth", "dress_warmth"):
        if _g(row, c) == "시원":
            return 0
    for c in ("top_sleeve", "outer_sleeve", "dress_sleeve"):
        if _g(row, c) in ("민소매", "반팔", "캡"):
            return 0
    if _g(row, "bottom_length") in ("미니", "미디", "니렝스"):
        return 0
    if _g(row, "dress_length") in ("미니", "미디", "니렝스"):
        return 0
    if _g(row, "top_category") == "브라탑":
        return 0
    warm = (
        _g(row, "outer_category") is not None
        or _g(row, "top_warmth") == "따뜻"
        or _g(row, "top_category") in ("니트웨어", "후드티")
        or _g(row, "dress_warmth") == "따뜻"
    )
    if not warm:
        return 0
    return _tier(row, _WINTER_LABELS)


def springfall_fit(row) -> int:
    """봄가을: 패딩·퍼/무스탕 아우터 제외 (소재는 쉼표 결합 다중값)."""
    if _g(row, "outer_category") == "패딩":
        return 0
    mat = _g(row, "outer_material")
    if mat is not None and ("퍼" in mat or "무스탕" in mat):
        return 0
    return _tier(row, _SPRINGFALL_LABELS)
