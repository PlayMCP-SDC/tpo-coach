# 계절 신뢰성 개선 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 코디 추천에서 계절 부적합 코디 노출을 0건으로 만든다 — season 상시 확정 + 여름 하드필터 강화 + 여름 소프트 점수 수정.

**Architecture:** `db/season.py`(계절 규칙 단일 출처)에 `resolve_season()`(명시값 > 현재 월 KST)을 추가하고, `season_where("여름")`의 SQL WHERE 를 강화하며, `tools/recommend.py`에서 by_situation 의 `season` 을 필수 파라미터로 바꾸고 모든 경로가 `resolve_season()` 을 통과하게 한다. 풀이 부족하면 채우지 않고 적게 반환 + 안내.

**Tech Stack:** Python 3.10+, uv, FastMCP(`mcp[cli]`), SQLite(read-only), pytest(in-memory transport), ruff.

**Spec:** `docs/superpowers/specs/2026-07-02-season-reliability-design.md`

## Global Constraints

- 패키지/실행 관리는 **uv**: 테스트 `uv run pytest`, 린트 `uv run ruff check .`
- stdio transport 에서 stdout(print) 금지 — 로그는 stderr/logging 만
- 모든 도구는 타입 힌트 + docstring (스키마 자동 생성), description 은 영문 권장 + 1,024자 이내
- 도구 응답속도 평균 100ms / p99 3,000ms 이내
- 주석·docstring 은 기존 코드처럼 한국어, 한 줄 88자 이내(ruff 기본)
- 커밋은 태스크마다 1회, 메시지는 기존 관례(`feat:`/`fix:`/`test:` + 한국어 요약)

---

### Task 1: `resolve_season()` — 계절 결정 체인

**Files:**
- Modify: `src/playmcp_server/db/season.py` (모듈 docstring + 상단에 추가)
- Test: `tests/test_season.py`

**Interfaces:**
- Consumes: 기존 `SEASONS: frozenset[str]` (같은 모듈)
- Produces: `resolve_season(explicit: str | None, now: datetime | None = None) -> str` — 항상 `"봄가을" | "여름" | "겨울"` 중 하나를 반환. Task 4 가 import 한다.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season.py` 상단 import 에 추가하고 파일 끝에 테스트를 붙인다:

```python
# import 블록에 추가
from datetime import datetime

from playmcp_server.db.season import resolve_season
```

```python
# 파일 끝에 추가
def test_resolve_season_explicit_wins() -> None:
    # 유효한 명시값은 월과 무관하게 그대로
    assert resolve_season("여름", now=datetime(2026, 1, 15)) == "여름"
    assert resolve_season("겨울", now=datetime(2026, 7, 2)) == "겨울"


def test_resolve_season_invalid_falls_back_to_month() -> None:
    # 미지원 문자열은 무시하고 월 기본값으로 폴백
    assert resolve_season("겨울잠", now=datetime(2026, 7, 2)) == "여름"


def test_resolve_season_none_uses_current_month() -> None:
    # now 미주입 시에도 항상 유효한 계절을 돌려준다
    assert resolve_season(None) in SEASONS


@pytest.mark.parametrize(
    ("month", "season"),
    [
        (1, "겨울"), (2, "겨울"), (3, "봄가을"), (5, "봄가을"),
        (6, "여름"), (8, "여름"), (9, "봄가을"), (10, "봄가을"),
        (11, "겨울"), (12, "겨울"),
    ],
)
def test_resolve_season_month_boundaries(month: int, season: str) -> None:
    assert resolve_season(None, now=datetime(2026, month, 1)) == season
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season.py -k resolve_season -v`
Expected: FAIL — `ImportError: cannot import name 'resolve_season'`

- [ ] **Step 3: 최소 구현**

`src/playmcp_server/db/season.py` — 모듈 docstring 을 교체하고, `SEASONS` 정의 아래에 추가:

```python
"""계절 규칙 단일 출처 — 결정 체인과 하드 필터 SQL 조각.

resolve_season: 명시 파라미터 > 현재 월(KST) 로 계절을 항상 확정한다.
season_where: 한 부위라도 계절 금지 조건에 걸리면 코디 전체 제외. 그래서
'유지' 조건은 각 배제 조건의 부정을 AND 로 결합한다. NULL/결측 값은
통과(제외하지 않음). 규칙 근거·매핑표: docs/idea/weather_role.md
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
```

(기존 `_WARMTH_COLS` 이하 코드는 그대로 둔다.)

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season.py -v`
Expected: 신규 4개 포함 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "feat: resolve_season 계절 결정 체인 추가 (명시값 > 현재 월 KST)"
```

---

### Task 2: 여름 하드필터 강화

**Files:**
- Modify: `src/playmcp_server/db/season.py` (`season_where` 의 여름 분기)
- Test: `tests/test_season.py`

**Interfaces:**
- Consumes: 기존 `_ne`, `_not_in` 헬퍼 (같은 모듈)
- Produces: `season_where("여름")` 이 강화된 WHERE 조각을 반환 (시그니처 불변: `(str) -> tuple[str, list[str]]`)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season.py` 의 `test_summer_excludes_warm_coat_maxi` 아래에 추가:

```python
def test_summer_v2_excludes_outer_longsleeve_knit_hoodie(db) -> None:
    _insert(db, "ok", top_sleeve="반팔", top_category="티셔츠")
    _insert(db, "half", top_sleeve="7부소매")           # 7부 → 통과
    _insert(db, "nulls")                                 # 전부 결측 → 통과
    _insert(db, "cardi", outer_category="가디건")        # 아우터 → 탈락
    _insert(db, "long", top_sleeve="긴팔")               # 긴팔 상의 → 탈락
    _insert(db, "dlong", dress_sleeve="긴팔")            # 긴팔 원피스 → 탈락
    _insert(db, "knit", top_category="니트웨어")         # 니트웨어 → 탈락
    _insert(db, "hood", top_category="후드티")           # 후드티 → 탈락
    db.commit()
    assert _kept(db, "여름") == {"ok", "half", "nulls"}
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season.py::test_summer_v2_excludes_outer_longsleeve_knit_hoodie -v`
Expected: FAIL — kept 집합에 `cardi`, `long`, `dlong`, `knit`, `hood` 가 포함됨

- [ ] **Step 3: 구현**

`src/playmcp_server/db/season.py` 의 `season_where` 여름 분기를 교체:

```python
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
```

(기존 `add(_not_in("outer_category", ("코트", "패딩")))` 줄은 삭제 — 전면 제외에 포섭된다.)

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season.py -v`
Expected: 전체 PASS — 기존 `test_summer_excludes_warm_coat_maxi` 는 코트 행이 `outer_category IS NULL` 규칙으로 여전히 탈락하므로 수정 없이 통과한다

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "feat: 여름 하드필터 강화 — 아우터·긴팔·니트/후드 제외"
```

---

### Task 3: 여름 소프트 점수에 원피스 소매 반영

**Files:**
- Modify: `src/playmcp_server/db/season.py` (`_summer_score`)
- Test: `tests/test_season.py`

**Interfaces:**
- Consumes: 없음
- Produces: `_summer_score() -> str` (시그니처 불변, SQL CASE 식 확장)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season.py` 의 `test_summer_score_values` 를 교체:

```python
def test_summer_score_values(db) -> None:
    e = _summer_score()
    assert _score(db, e, top_sleeve="반팔") == 1.0
    assert _score(db, e, top_sleeve="민소매") == 1.0
    assert _score(db, e, top_sleeve="캡") == 1.0
    assert _score(db, e, dress_sleeve="민소매") == 1.0  # 원피스 코디도 만점
    assert _score(db, e, top_sleeve="긴팔") == 0.0
    assert _score(db, e, dress_sleeve="긴팔") == 0.0
    assert _score(db, e, top_sleeve=None) == 0.0
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season.py::test_summer_score_values -v`
Expected: FAIL — `dress_sleeve="민소매"` 가 0.0

- [ ] **Step 3: 구현**

`src/playmcp_server/db/season.py` 의 `_summer_score` 를 교체:

```python
def _summer_score() -> str:
    """여름 선호점수: 상의·원피스 소매가 반팔·민소매·캡이면 1.0, 아니면 0.0."""
    return (
        "CASE WHEN top_sleeve IN ('반팔','민소매','캡') "
        "OR dress_sleeve IN ('반팔','민소매','캡') THEN 1.0 ELSE 0.0 END"
    )
```

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season.py -v`
Expected: 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "fix: 여름 소프트 점수에 원피스 소매 반영 — 민소매 원피스 역전 해소"
```

---

### Task 4: recommend.py 배선 — season 필수화·상시 확정·풀 부족 안내

**Files:**
- Modify: `src/playmcp_server/tools/recommend.py`
- Test: `tests/test_recommend.py` (기존 테스트 갱신 포함 — 동작 변경으로 필수)

**Interfaces:**
- Consumes: `resolve_season(explicit, now=None) -> str` (Task 1)
- Produces: `recommend_outfits_by_situation` 의 `season: str` 필수(enum 3종), `recommend_outfits_by_style` 의 `season: str | None = None` 유지. `_recommend` 시그니처 불변(내부에서 season 확정).

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_recommend.py` 에 추가:

```python
def test_recommend_resolves_missing_season(monkeypatch) -> None:
    # season 미지정이어도 _recommend 가 항상 유효한 계절로 확정해 넘긴다
    from playmcp_server.db.season import SEASONS
    from playmcp_server.tools import recommend as rec

    seen = {}

    class _Fake:
        def sample_outfits(self, *, style, n, season=None):
            seen["season"] = season
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    rec._recommend(["모던"], 1, title="", label_styles=False, season=None)
    assert seen["season"] in SEASONS


def test_recommend_appends_notice_when_pool_short(monkeypatch) -> None:
    # 풀이 요청 개수보다 적으면 채우지 않고 안내 한 줄을 붙인다
    from playmcp_server.tools import recommend as rec

    class _Fake:
        def sample_outfits(self, *, style, n, season=None):
            return [Outfit(id="a", image_url="u/a", style=style)]

    monkeypatch.setattr(rec, "get_repository", lambda: _Fake())
    out = rec._recommend(
        ["모던"], 5, title="", label_styles=False, season="여름"
    )
    assert out.count("![코디]") == 1
    assert "1건뿐" in out


@pytest.mark.asyncio
async def test_by_situation_schema_requires_season(client_session) -> None:
    # 상황 도구는 season 이 필수 + enum 3종(널 없음)이어야 한다
    async with client_session() as client:
        tools = (await client.list_tools()).tools
    tool = next(t for t in tools if t.name == "recommend_outfits_by_situation")
    assert "season" in tool.inputSchema.get("required", [])
    prop = tool.inputSchema["properties"]["season"]
    assert set(prop.get("enum", [])) == {"봄가을", "여름", "겨울"}
```

- [ ] **Step 2: 기존 테스트를 새 계약으로 갱신**

`tests/test_recommend.py` 에서 — season 이 항상 확정되므로 결정적 결과가 필요한 기존 테스트에 `"봄가을"`(small_db 전 행 통과)을 명시한다:

1. `test_recommend_two_styles_distributes` 의 호출을 교체:

```python
    out = _recommend(
        ["로맨틱", "스트리트"], 3, title="", label_styles=False, season="봄가을"
    )
```

2. by_situation 을 호출하는 테스트 4곳의 arguments 에 `"season": "봄가을"` 추가:
   - `test_by_situation_multi_style_distributes`
   - `test_by_situation_heading_omits_styles_absent_from_results`
   - `test_by_situation_filters_invalid_styles`
   - `test_by_situation_all_invalid_guides`

   예 (multi_style_distributes):

```python
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "주말 소개팅", "styles": ["로맨틱", "스트리트"],
             "n": 3, "season": "봄가을"},
        )
```

- [ ] **Step 3: 실패 확인**

Run: `uv run pytest tests/test_recommend.py -v`
Expected: 신규 3개 FAIL (`resolve` 미배선 → seen["season"] is None, 안내 문구 없음, required 에 season 없음). 갱신한 기존 테스트는 PASS 유지.

- [ ] **Step 4: 구현**

`src/playmcp_server/tools/recommend.py` 수정 4곳:

1. import 에 추가:

```python
from playmcp_server.db.season import resolve_season
```

2. `_recommend` 의 본문에서 season 확정 + 부족 안내 (docstring 도 함께 갱신):

```python
def _recommend(
    styles: list[str],
    n: int,
    *,
    title: str,
    label_styles: bool,
    season: str | None = None,
) -> str:
    """styles 정규화 → 계절 확정 → 스타일별 표본 → 라운드로빈 → 마크다운.

    season 은 resolve_season 으로 항상 확정된다(유효 명시값 > 현재 월 KST).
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
        repo.sample_outfits(style=s, n=k, season=season) for s in valid
    ]
    outfits = _interleave(pools)[:k]
    if not outfits:
        return "해당 조건의 코디를 찾지 못했습니다. 다른 스타일/계절로 시도해 보세요."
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
    return f"{header}\n\n{body}" if header else body
```

3. `recommend_outfits_by_situation` — `season` 을 필수로 바꾸고 `n` 앞으로 이동 (필수 파라미터는 기본값 파라미터보다 앞), docstring 갱신:

```python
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
    ) -> str:
        """Recommends varied outfit sets (코디) for a situation for TPO Coach(티피오
        코치).

        Given a free-text situation, infer the Korean styles that fit it (ordered by
        best fit) and pass them as `styles`, choosing ONLY from the supported styles.
        Always infer the season from the situation and pass it as `season`
        (봄가을·여름·겨울) — season-inappropriate coordinations are hard-filtered
        out. If no season is implied, pass the current season in Korea. The tool
        samples random outfits across the styles (round-robin). Unsupported styles
        are ignored; if none are valid, the valid style list is returned.

        Args:
            situation: User's situation in free text (e.g. "여름 소개팅"). Echoed only.
            styles: Supported styles fitting the situation, best fit first (1개 이상).
            season: REQUIRED Korean season (봄가을·여름·겨울) to hard-filter by.
            n: Number of outfits to recommend. Clamped to 1-10, default 3.

        Returns:
            Markdown: situation/styles heading + recommended outfits across styles.
        """
        title = f"**{situation}**에 어울리는 코디 추천"
        return _recommend(
            styles, n, title=title, label_styles=True, season=season
        )
```

4. `recommend_outfits_by_style` — 시그니처는 그대로, `season` 의 Field description 과 docstring 만 서버 기본값을 알리도록 갱신:

```python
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
```

docstring 의 season Args 줄을 교체:

```python
            season: Optional Korean season, one of 봄가을·여름·겨울.
                Defaults to the current season in Korea when omitted.
```

- [ ] **Step 5: 통과 확인**

Run: `uv run pytest tests/test_recommend.py -v`
Expected: 전체 PASS (신규 3개 + 갱신 5곳 포함)

- [ ] **Step 6: 커밋**

```bash
git add src/playmcp_server/tools/recommend.py tests/test_recommend.py
git commit -m "feat: season 상시 확정 — by_situation 필수화, 월 기본값, 풀 부족 안내"
```

---

### Task 5: 통합 검증 — 여름 오추천 0건 + 성능 가드

**Files:**
- Test: `tests/test_recommend.py`

**Interfaces:**
- Consumes: Task 1~4 전부 (도구 레벨 end-to-end)
- Produces: 없음 (검증 전용)

- [ ] **Step 1: 통합 테스트 작성**

`tests/test_recommend.py` 에 추가:

```python
@pytest.fixture
def seasonal_db(tmp_path, monkeypatch):
    """계절 라벨이 있는 임시 DB — 여름 필터 통합 검증용.

    여름 적합 2건(s1·s2) + 부적합 3건(w1 긴팔, w2 니트웨어, w3 아우터).
    """
    db = tmp_path / "s.db"
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO outfits (id,image_url,style,top_category,top_sleeve,"
        "outer_category,top_warmth) VALUES (?,?,?,?,?,?,?)",
        [
            ("s1", "https://img/s1.jpg", "모던", "티셔츠", "반팔", None, "시원"),
            ("s2", "https://img/s2.jpg", "모던", "블라우스", "민소매", None, None),
            ("w1", "https://img/w1.jpg", "모던", "티셔츠", "긴팔", None, None),
            ("w2", "https://img/w2.jpg", "모던", "니트웨어", "반팔", None, None),
            ("w3", "https://img/w3.jpg", "모던", "티셔츠", "반팔", "가디건", None),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_summer_recommendation_has_no_offseason_items(
    seasonal_db, client_session
) -> None:
    # 여름 추천엔 긴팔·니트·아우터가 0건, 부족하면 채우지 않고 안내
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "여름 휴가", "styles": ["모던"],
             "n": 5, "season": "여름"},
        )
    text = res.content[0].text
    for bad in ("w1", "w2", "w3"):
        assert f"https://img/{bad}.jpg" not in text
    assert text.count("![코디]") == 2
    assert "2건뿐" in text


@pytest.mark.asyncio
async def test_by_style_defaults_to_resolved_season(
    seasonal_db, client_session, monkeypatch
) -> None:
    # by_style 에서 season 생략 → 서버가 확정한 계절로 필터된다
    from playmcp_server.tools import recommend as rec

    monkeypatch.setattr(rec, "resolve_season", lambda s, now=None: "여름")
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_style", {"style": "모던", "n": 5}
        )
    text = res.content[0].text
    for bad in ("w1", "w2", "w3"):
        assert f"https://img/{bad}.jpg" not in text
    assert text.count("![코디]") == 2
```

- [ ] **Step 2: 실행 확인**

Run: `uv run pytest tests/test_recommend.py -k "offseason or defaults_to_resolved" -v`
Expected: 2개 PASS (Task 4 까지 구현돼 있으므로 바로 통과해야 한다 — 실패하면 배선 버그)

- [ ] **Step 3: 성능 가드에 여름 필터 추가**

`tests/test_recommend.py` 의 `test_sample_perf_on_real_db` 에서 timing 블록을 교체 (강화된 WHERE 가 p99 예산을 위협하지 않는지 동봉 DB 로 확인):

```python
    try:
        repo = repository.get_repository()
        t0 = time.perf_counter()
        out = repo.sample_outfits(style="스트리트", n=3)
        elapsed = time.perf_counter() - t0
        t1 = time.perf_counter()
        out_summer = repo.sample_outfits(style="스트리트", n=3, season="여름")
        elapsed_summer = time.perf_counter() - t1
    finally:
        repository.reset_repository()
    assert len(out) == 3
    assert elapsed < 1.0, f"sample 너무 느림: {elapsed:.3f}s (p99 3s 위험)"
    assert len(out_summer) == 3
    assert elapsed_summer < 1.0, (
        f"여름 필터 sample 너무 느림: {elapsed_summer:.3f}s (p99 3s 위험)"
    )
```

- [ ] **Step 4: 전체 스위트 + 린트**

Run: `uv run pytest && uv run ruff check .`
Expected: 전체 PASS, 린트 위반 0건

- [ ] **Step 5: 커밋**

```bash
git add tests/test_recommend.py
git commit -m "test: 여름 오추천 0건 통합 검증 + 계절 필터 성능 가드"
```
