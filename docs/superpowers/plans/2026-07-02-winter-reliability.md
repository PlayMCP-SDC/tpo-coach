# 겨울·봄가을 신뢰성 개선 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 겨울 추천에서 "얇은 상의 한 장" 코디 0건, 봄가을 추천에서 퍼·무스탕 아우터 0건을 보장한다.

**Architecture:** `db/season.py` 만 수정한다 — `season_where("겨울")` 에 포함형 조건(아우터 OR 보온 상의·원피스) 추가, `_winter_score()` 를 보온 중심으로 교체, `season_where("봄가을")` 에 퍼·무스탕 LIKE 제외 추가. 도구 시그니처·resolve_season·풀 부족 안내는 이전 사이클(PR #12) 그대로 사용한다.

**Tech Stack:** Python 3.10+, uv, SQLite(read-only), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-07-02-winter-reliability-design.md`

## Global Constraints

- 패키지/실행 관리는 **uv**: 테스트 `uv run pytest`, 린트 `uv run ruff check .`
- stdio transport 에서 stdout(print) 금지 — src/ 에 print 추가 금지
- 주석·docstring 은 한국어, 한 줄 88자 이내(ruff 기본)
- 배제형 규칙의 NULL-통과 정책은 유지. **겨울 포함형 규칙만 예외** — 양성
  근거(아우터/보온 라벨)가 없으면 제외 (스펙 4.1)
- 커밋은 태스크마다 1회, 메시지는 각 태스크 Step 에 명시된 것 사용

---

### Task 1: 겨울 하드필터 — 포함형 조건 추가

**Files:**
- Modify: `src/playmcp_server/db/season.py` (모듈 docstring + `season_where` 겨울 분기)
- Test: `tests/test_season.py`

**Interfaces:**
- Consumes: 기존 `season_where(str) -> tuple[str, list[str]]`, 테스트 헬퍼 `_insert`/`_kept`
- Produces: `season_where("겨울")` 이 포함형 조건을 담은 WHERE 조각 반환 (시그니처 불변)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season.py` 의 `test_winter_excludes_cool_sleeveless_mini_bratop` 를 아래로 교체하고 (— "maxi" 행은 맥시 하의만 있고 나머지 결측이라 포함형 조건에 걸려 이제 탈락한다), 그 아래에 신규 테스트를 추가한다:

```python
def test_winter_excludes_cool_sleeveless_mini_bratop(db) -> None:
    _insert(db, "ok", top_warmth="따뜻", top_sleeve="긴팔", bottom_length="발목")
    _insert(db, "cool", top_warmth="시원")             # 시원 → 탈락
    _insert(db, "sleeve", top_sleeve="반팔")           # 반팔 → 탈락
    _insert(db, "mini", dress_length="미니")           # 미니 → 탈락
    _insert(db, "bra", top_category="브라탑")          # 브라탑 → 탈락
    _insert(db, "midi", bottom_length="미디")          # (v2) 미디 하의 → 탈락
    _insert(db, "knee", dress_length="니렝스")         # (v2) 니렝스 원피스 → 탈락
    _insert(db, "maxi", bottom_length="맥시")          # (v3) 보온 근거 없음 → 탈락
    db.commit()
    assert _kept(db, "겨울") == {"ok"}


def test_winter_requires_outer_or_warm_layer(db) -> None:
    # (v3) 포함형: 아우터 또는 보온 상의·원피스가 있어야 겨울 통과
    _insert(db, "outer", outer_category="재킷")        # 아우터 → 통과
    _insert(db, "warmtop", top_warmth="따뜻")          # 보온 소재 상의 → 통과
    _insert(db, "knit", top_category="니트웨어")       # 니트 → 통과
    _insert(db, "hood", top_category="후드티")         # 후드 → 통과
    _insert(db, "warmdress", dress_warmth="따뜻")      # 보온 원피스 → 통과
    _insert(db, "thin", top_category="티셔츠", top_sleeve="긴팔")  # 얇은 한 장 → 탈락
    _insert(db, "empty")                               # 전부 결측 → 탈락
    db.commit()
    assert _kept(db, "겨울") == {
        "outer", "warmtop", "knit", "hood", "warmdress"
    }
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season.py -k winter -v`
Expected: 두 테스트 FAIL — kept 집합에 `maxi` / `thin`, `empty` 가 포함됨

- [ ] **Step 3: 구현**

`src/playmcp_server/db/season.py` — 두 곳 수정.

(1) 모듈 docstring 을 교체 (NULL 정책의 겨울 예외 명시):

```python
"""계절 규칙 단일 출처 — 결정 체인과 하드 필터 SQL 조각.

resolve_season: 명시 파라미터 > 현재 월(KST) 로 계절을 항상 확정한다.
season_where: 한 부위라도 계절 금지 조건에 걸리면 코디 전체 제외. 그래서
'유지' 조건은 각 배제 조건의 부정을 AND 로 결합한다. 배제형 규칙에서
NULL/결측 값은 통과(제외하지 않음). 예외: 겨울의 포함형 조건은 양성
근거(아우터 또는 보온 상의·원피스)를 요구한다 — 관련 라벨이 전부 결측인
코디는 겨울 부적합으로 취급. 규칙 근거·매핑표: docs/idea/weather_role.md
"""
```

(2) `season_where` 의 겨울 분기 끝에 포함형 조건을 추가:

```python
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
```

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season.py -v`
Expected: 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "feat: 겨울 하드필터 포함형 조건 — 아우터 또는 보온 상의·원피스 필수"
```

---

### Task 2: 겨울 소프트 점수 — 보온 중심 재설계

**Files:**
- Modify: `src/playmcp_server/db/season.py` (`_winter_score`)
- Test: `tests/test_season.py`

**Interfaces:**
- Consumes: 없음
- Produces: `_winter_score() -> str` (시그니처 불변, SQL CASE 식 교체 — `season_order_by` 는 수정 불필요)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season.py` 의 `test_winter_score_values` 를 교체:

```python
def test_winter_score_values(db) -> None:
    e = _winter_score()
    assert _score(db, e, outer_category="코트") == 1.0            # 따뜻 아우터
    assert _score(db, e, outer_category="점퍼", outer_warmth="따뜻") == 1.0
    assert _score(db, e, outer_category="재킷") == 0.5            # 일반 아우터
    assert _score(db, e, top_category="니트웨어") == 0.5
    assert _score(db, e, top_warmth="따뜻") == 0.5
    assert _score(db, e, dress_warmth="따뜻") == 0.5
    assert _score(db, e) == 0.0                                   # 전부 결측
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season.py::test_winter_score_values -v`
Expected: FAIL — 기장 기반 점수라 `outer_category="코트"` 가 0.0

- [ ] **Step 3: 구현**

`src/playmcp_server/db/season.py` 의 `_winter_score` 를 교체:

```python
def _winter_score() -> str:
    """겨울 선호점수: 따뜻 아우터 1.0 > 일반 아우터·보온 상의·원피스 0.5."""
    return (
        "CASE WHEN outer_warmth = '따뜻' "
        "OR outer_category IN ('코트','패딩') THEN 1.0 "
        "WHEN outer_category IS NOT NULL OR top_warmth = '따뜻' "
        "OR top_category IN ('니트웨어','후드티') "
        "OR dress_warmth = '따뜻' THEN 0.5 ELSE 0.0 END"
    )
```

(0.5 단의 조건은 Task 1 의 포함형 조건과 동일하다. 하드필터 통과분은 항상
0.5 이상이지만 ELSE 0.0 은 점수 식 단독 사용 대비 방어적으로 둔다 — 스펙 4.2.)

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season.py -v`
Expected: 전체 PASS (`test_order_by_only_summer_winter` 는 점수 식 내용과 무관하므로 그대로 통과)

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "feat: 겨울 소프트 점수 보온 중심 재설계 — 따뜻 아우터 우선"
```

---

### Task 3: 봄가을 — 퍼·무스탕 아우터 제외

**Files:**
- Modify: `src/playmcp_server/db/season.py` (`season_where` 봄가을 분기)
- Test: `tests/test_season.py`

**Interfaces:**
- Consumes: 기존 `_ne` 헬퍼
- Produces: `season_where("봄가을")` 이 퍼·무스탕 제외 조각 포함 (시그니처 불변)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_season.py` 의 `test_springfall_only_excludes_padding` 를 아래로 교체한다 (이름도 바뀐다):

```python
def test_springfall_excludes_padding_fur_mustang(db) -> None:
    _insert(db, "wool", outer_warmth="따뜻", outer_category="코트",
            outer_material="울/캐시미어")                            # 통과
    _insert(db, "linen", top_warmth="시원")                          # 통과
    _insert(db, "pad", outer_category="패딩")                        # 패딩 → 탈락
    _insert(db, "fur", outer_category="코트", outer_material="퍼")   # 퍼 → 탈락
    _insert(db, "must", outer_category="점퍼",
            outer_material="무스탕")                                 # 무스탕 → 탈락
    _insert(db, "multi", outer_category="코트",
            outer_material="벨벳,퍼")                                # 다중값 → 탈락
    db.commit()
    assert _kept(db, "봄가을") == {"wool", "linen"}
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_season.py::test_springfall_excludes_padding_fur_mustang -v`
Expected: FAIL — kept 집합에 `fur`, `must`, `multi` 가 포함됨

- [ ] **Step 3: 구현**

`src/playmcp_server/db/season.py` 의 봄가을 분기를 교체:

```python
    elif season == "봄가을":
        add(_ne("outer_category", "패딩"))
        # (v3) 퍼·무스탕 아우터 제외 — 소재는 쉼표 결합 다중값이라 LIKE 매칭.
        # 통제 어휘 25종 중 '퍼'/'무스탕'을 부분 문자열로 갖는 다른 소재 없음.
        clauses.append(
            "(outer_material IS NULL OR (outer_material NOT LIKE '%퍼%' "
            "AND outer_material NOT LIKE '%무스탕%'))"
        )
```

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_season.py -v`
Expected: 전체 PASS

- [ ] **Step 5: 커밋**

```bash
git add src/playmcp_server/db/season.py tests/test_season.py
git commit -m "feat: 봄가을 퍼·무스탕 아우터 제외"
```

---

### Task 4: 통합 검증 — 겨울 오추천 0건 + 성능 가드

**Files:**
- Test: `tests/test_recommend.py`

**Interfaces:**
- Consumes: Task 1~3 전부 (도구 레벨 end-to-end). 기존 `seasonal_db` 픽스처 패턴과 `client_session` 픽스처(conftest.py)를 따른다.
- Produces: 없음 (검증 전용)

- [ ] **Step 1: 통합 테스트 작성**

`tests/test_recommend.py` 의 `seasonal_db` 픽스처 아래에 추가:

```python
@pytest.fixture
def winter_db(tmp_path, monkeypatch):
    """겨울 필터 통합 검증용 임시 DB.

    겨울 적합 2건(k1 코트, k2 패딩) + '얇은 상의 한 장' 플랜트 2건(t1·t2).
    """
    db = tmp_path / "w.db"
    conn = sqlite3.connect(db)
    schema.init_schema(conn)
    conn.executemany(
        "INSERT INTO outfits (id,image_url,style,top_category,top_sleeve,"
        "outer_category) VALUES (?,?,?,?,?,?)",
        [
            ("k1", "https://img/k1.jpg", "모던", "니트웨어", "긴팔", "코트"),
            ("k2", "https://img/k2.jpg", "모던", "티셔츠", "긴팔", "패딩"),
            ("t1", "https://img/t1.jpg", "모던", "티셔츠", "긴팔", None),
            ("t2", "https://img/t2.jpg", "모던", "셔츠", "긴팔", None),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("CLOTHING_DB_PATH", str(db))
    repository.reset_repository()
    yield
    repository.reset_repository()


@pytest.mark.asyncio
async def test_winter_recommendation_has_no_thin_outfits(
    winter_db, client_session
) -> None:
    # 겨울 추천엔 '얇은 상의 한 장' 코디가 0건, 부족하면 채우지 않고 안내
    async with client_session() as client:
        res = await client.call_tool(
            "recommend_outfits_by_situation",
            {"situation": "겨울 데이트", "styles": ["모던"],
             "n": 5, "season": "겨울"},
        )
    text = res.content[0].text
    for bad in ("t1", "t2"):
        assert f"https://img/{bad}.jpg" not in text
    assert text.count("![코디]") == 2
    assert "2건뿐" in text
```

- [ ] **Step 2: 실행 확인**

Run: `uv run pytest tests/test_recommend.py::test_winter_recommendation_has_no_thin_outfits -v`
Expected: PASS (Task 1 까지 구현돼 있으므로 바로 통과해야 한다 — 실패하면 배선 버그로 보고)

- [ ] **Step 3: 성능 가드에 겨울 필터 추가**

`tests/test_recommend.py` 의 `test_sample_perf_on_real_db` 에서 timing 블록에 겨울 호출을 추가한다 (여름 블록 바로 아래):

```python
        t2 = time.perf_counter()
        out_winter = repo.sample_outfits(style="스트리트", n=3, season="겨울")
        elapsed_winter = time.perf_counter() - t2
```

그리고 assert 블록 끝에 추가:

```python
    assert len(out_winter) == 3
    assert elapsed_winter < 1.0, (
        f"겨울 필터 sample 너무 느림: {elapsed_winter:.3f}s (p99 3s 위험)"
    )
```

- [ ] **Step 4: 전체 스위트 + 린트**

Run: `uv run pytest && uv run ruff check .`
Expected: 전체 PASS, 린트 위반 0건

- [ ] **Step 5: 커밋**

```bash
git add tests/test_recommend.py
git commit -m "test: 겨울 얇은-상의 0건 통합 검증 + 겨울 필터 성능 가드"
```
