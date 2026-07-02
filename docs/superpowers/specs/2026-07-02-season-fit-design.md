# 빌드타임 season_fit + 라벨 1군 우선 샘플링 설계

- 날짜: 2026-07-02
- 상태: 승인됨 (자율 사이클 — 사용자가 결정 위임)
- 선행: 여름 개선(PR #12), 겨울·봄가을 개선(PR #14) — 두 사이클의 계절 규칙을
  전제로 하며, 이 브랜치는 PR #14 위에 스택된다.
- 범위: 계절 규칙의 빌드타임 사전계산(season_fit 컬럼), 라벨 완전(1군) 우선
  샘플링, 동봉 DB 파생 갱신
- 범위 밖: 봄가을 봄/가을 분리, 민소매 소프트 감점, 풀 사이즈 가드, 상시
  평가 하네스, 도구 스키마 변경

## 1. 배경과 문제

두 사이클을 거치며 `season_where()` 는 여름 7규칙 + 겨울 배제 5종·포함형
1개 + 봄가을 LIKE 매칭의 SQL 조각 조립기가 됐다. 두 가지 문제가 남는다:

1. **결측 라벨 무임승차** — 배제형 규칙은 NULL 통과라서, 라벨이 없어서
   운 좋게 통과한 코디(2군)가 라벨로 검증된 코디(1군)와 동급으로 추천된다.
2. **규칙의 런타임 갇힘** — 규칙이 SQL 문자열 안에 있어 감사·확장(봄가을
   분리 등)이 어렵고, 스타일×계절 풀 사이즈를 빌드 시점에 점검할 수 없다.

실측 (DB 262,544건, 현행 규칙 기준):

| 계절 | 통과(fit ≥ 1) | 1군 (라벨 근거 완전) | 2군 (결측 통과) |
|---|---|---|---|
| 여름 | 66,094 | 54,790 | 11,304 (17%) |
| 겨울 | 16,835 | 11,227 | 5,608 (33%) |
| 봄가을 | 145,760 | 145,408 | 352 (0.2%) |

1군만으로도 풀이 충분해 "1군 우선, 부족 시 2군 보충" 정책의 비용이 낮다.

**리빌드 불필요**: 계절 규칙이 참조하는 값은 전부 기존 컬럼에 있으므로,
K-Fashion 원천 JSON 재파싱 없이 동봉 DB 에 파생(derive)만 돌리면 된다.
빌드(`build_db`)에도 같은 로직을 넣어 미래 리빌드와 일치를 보장한다.

## 2. 목표 / 비목표

**목표**: (1) 계절 적합 판정을 빌드타임 컬럼(`summer_fit`·`winter_fit`·
`springfall_fit`, 값 0/1/2)으로 이전. (2) 샘플링이 1군(값 1)을 우선하고
부족할 때만 2군(값 2)으로 보충. (3) 추천 결과의 계절 신뢰성 보장은 기존과
동일 이상 (기존 통합 테스트 전부 유지).

**비목표**: 계절 규칙 자체의 변경(여름·겨울·봄가을 규칙은 PR #12·#14
그대로), 도구 시그니처·스키마 변경, 소프트 점수 변경.

## 3. 접근 방식 결정

- **채택: 파생 컬럼 + 단일 규칙 모듈** — 새 모듈 `db/season_fit.py` 에
  행 단위 순수 함수로 규칙을 두고, build_db(미래 빌드)와 derive CLI(동봉
  DB 갱신)가 공유한다. 런타임은 `WHERE {fit} >= 1` + 1군 우선 정렬로 단순화.
- 기각: 전체 리빌드(원천 967,806 JSON 재파싱 — 불필요, 파생으로 충분),
  런타임 2군 SQL 조각 추가(season_where 위에 조각을 더 쌓음 — 복잡도가
  임계 초과, 이 설계의 동기 그 자체), 이중 경로(fit 있으면 사용, 없으면
  season_where 폴백 — 유지보수 부담).

## 4. 설계

### 4.1 규칙 모듈 `db/season_fit.py` (신규)

행(dict 또는 `sqlite3.Row`) → 계절별 적합값을 계산하는 순수 함수 3개와
컬럼 매핑을 둔다. **규칙 내용은 PR #12·#14 의 `season_where` 와 동일**하다.

```python
SEASON_FIT_COLS: dict[str, str] = {
    "여름": "summer_fit", "겨울": "winter_fit", "봄가을": "springfall_fit",
}

def summer_fit(row) -> int: ...      # 0 부적합 / 1 적합·1군 / 2 적합·2군
def winter_fit(row) -> int: ...
def springfall_fit(row) -> int: ...
```

판정 2단계:

1. **적합/부적합 (0 vs 1·2)** — 기존 규칙 그대로:
   - 여름: 보온 '따뜻' 전 부위 제외, 아우터 전면 제외, 맥시 제외, 긴팔
     상의·원피스 제외, 니트웨어·후드티 제외. NULL 통과.
   - 겨울: 보온 '시원' 제외, 민소매·반팔·캡 제외, 미니·미디·니렝스 제외,
     브라탑 제외 (NULL 통과) + 포함형: 아우터 OR 따뜻 상의 OR 니트웨어·
     후드티 OR 따뜻 원피스 (양성 근거 요구).
   - 봄가을: 패딩 제외, 아우터 소재에 '퍼'/'무스탕' 포함 제외 (쉼표 결합
     다중값 — 부분 문자열 검사).
2. **1군/2군 (라벨 완전성)** — 적합 판정된 행에 대해, **존재하는 부위**
   (category 가 NULL 이 아닌 부위)의 그 계절 판정 관련 라벨이 하나라도
   NULL 이면 2군. 부위가 없으면(카테고리 NULL) 그 부위는 검사하지 않는다
   (부위 부재와 라벨 결측은 구분 불가 — 존재 부위만 본다).

계절별 판정 관련 라벨:

| 계절 | 상의 | 하의 | 아우터 | 원피스 |
|---|---|---|---|---|
| 여름 | sleeve, warmth | warmth, length | (존재 시 fit=0) | sleeve, warmth, length |
| 겨울 | sleeve, warmth | warmth, length | sleeve, warmth | sleeve, warmth, length |
| 봄가을 | — | — | material | — |

### 4.2 스키마 (`db/schema.py`)

`outfits` 에 nullable INTEGER 컬럼 3개 추가: `summer_fit`, `winter_fit`,
`springfall_fit` (NULL = 미파생 — 필터 `>= 1` 에서 자연 배제). 조회용
부분 인덱스 3개 추가:

```sql
CREATE INDEX idx_outfits_summer_fit
  ON outfits(style, summer_fit) WHERE deleted_at IS NULL;
-- winter_fit, springfall_fit 동일 패턴
```

### 4.3 빌드 통합 (`db/build_db.py`)

`parse_outfit()` 이 행 dict 완성 직후 `season_fit` 3함수로 컬럼 값을 채우고
`_INSERT` 에 3컬럼을 추가한다. 미래 리빌드는 자동으로 fit 을 갖는다.

### 4.4 파생 CLI (`db/derive_fit.py`, 신규)

```
python -m playmcp_server.db.derive_fit [--db <경로>]   # 기본: 동봉 DB
```

- 컬럼이 없으면 `ALTER TABLE ADD COLUMN` (있으면 값만 갱신 — 멱등).
- 전 행을 읽어 `season_fit` 함수로 3컬럼 UPDATE, 인덱스 생성.
- 완료 후 계절별 0/1/2 분포를 stderr 로 출력 (빌드타임 감사 지점).
- 동봉 DB 에 실행한 결과를 커밋한다 (68MB 재커밋 — v2 리빌드 전례 있음,
  Git LFS 전환은 별도 정비 항목).

### 4.5 런타임 전환 (`db/repository.py`)

`sample_outfits` 의 계절 필터를 `season_where` 조각에서 fit 컬럼으로 교체:

```sql
WHERE style = ? AND deleted_at IS NULL
  AND (is_complete IS NULL OR is_complete = 1)
  AND {fit_col} >= 1
ORDER BY ({fit_col} <> 1),            -- 1군 우선, 부족 시에만 2군
         {랜덤(0~1) − 0.85 × 소프트점수}
LIMIT ?
```

- `season` → 컬럼 매핑은 `SEASON_FIT_COLS`. 미지원 season 은 기존처럼
  필터 없음 (resolve_season 이 유효값을 보장하므로 방어선일 뿐).
- 소프트 점수(`season_order_by`)는 변경 없음 — 1군 안에서, 그리고 2군
  안에서 각각 기존 가중 랜덤이 적용된다.

### 4.6 정리 (`db/season.py`)

`season_where` 와 `_ne`/`_not_in` 헬퍼를 삭제한다 (규칙은 season_fit 으로
이전, 유일 소비자였던 repository 는 fit 컬럼 사용). `resolve_season`·
`season_order_by`·소프트 점수는 그대로 유지. 모듈 docstring 을 "계절 결정
체인 + 소프트 선호"로 갱신하고, 규칙 위치는 season_fit.py 를 가리킨다.

### 4.7 테스트 픽스처 영향

임시 DB 픽스처(`small_db`·`seasonal_db`·`winter_db`, `tests/test_repository.py`
의 픽스처)는 INSERT 후 fit 이 NULL 이라 필터에 전멸한다 → 각 픽스처가
INSERT 후 `derive_fit.derive(conn)` 를 호출하도록 갱신 (derive 의 통합
검증을 겸한다). `tests/test_season.py` 의 season_where 테스트들은
`tests/test_season_fit.py` 의 순수 함수 테스트로 이전한다 (동일 케이스,
tier 검증 추가).

## 5. 데이터 흐름

```
빌드/파생:  build_db 또는 derive_fit → season_fit.{summer,winter,springfall}_fit
            → outfits.{*_fit} 컬럼 (0/1/2) + 분포 감사 출력
런타임:     resolve_season(season) → sample_outfits
            → WHERE {fit} >= 1 ORDER BY 1군우선, 가중랜덤 → 이하 기존과 동일
```

## 6. 에러 처리

- derive: DB 파일 없음 → fail-fast (기존 get_repository 와 동일 메시지 톤).
- repository: fit 컬럼 없는 DB(파생 전) → SQL 오류로 즉시 표면화 —
  숨은 폴백을 두지 않는다 (동봉 DB 는 이 사이클에서 파생 완료 상태로 커밋).
- 미지원 season 문자열: 필터 없음 (기존 동작 유지).

## 7. 테스트

- **season_fit 단위** (`tests/test_season_fit.py` 신규): 기존
  test_season.py 의 여름/겨울/봄가을 케이스를 순수 함수로 재검증 + tier
  케이스 (여름: 반팔+시원 → 1, 소매만 있고 보온 NULL → 2, 니트웨어 → 0;
  겨울: 코트+라벨완전 → 1, 코트+보온 NULL → 2, 얇은 한 장 → 0; 봄가을:
  아우터 소재 NULL → 2, 퍼 → 0 등).
- **build_db**: 빌드된 행에 fit 3컬럼이 채워지는지 (기존 test_build_db 확장).
- **derive 단위**: 임시 DB 에 derive 실행 → 컬럼 생성·값·멱등성(2회 실행
  동일) 검증.
- **repository**: 1군 우선 검증 — 1군 m건 + 2군 rows, n ≤ m 이면 1군만,
  n > m 이면 2군 보충. 기존 계절 필터 동작 회귀.
- **통합**: 기존 여름·겨울 통합 테스트(플랜트 0건, 부족 안내) 픽스처에
  derive 적용 후 그대로 통과.
- **실 DB**: 파생된 동봉 DB 에서 추천 대상 행(`deleted_at IS NULL AND
  (is_complete IS NULL OR is_complete = 1)`) 기준 fit ≥ 1 카운트가 §1 표와
  일치(±0) 검증 + 기존 성능 가드 3콜 유지.

## 8. 결정 기록

| 결정 | 선택 | 근거 |
|---|---|---|
| 사전계산 방식 | 파생(derive) — 리빌드 불필요 | 규칙 입력이 전부 기존 컬럼, 원천 재파싱은 낭비 |
| fit 값 설계 | 단일 컬럼에 0/1/2 (부적합/1군/2군) | 2군 정책이 컬럼 하나로 표현, 쿼리 단순 |
| 1군 기준 | 존재 부위의 계절 관련 라벨 완전성 | 부위 부재와 라벨 결측은 구분 불가 — 존재 부위만 검사 |
| 2군 처리 | 배제하지 않고 후순위 | 겨울 2군 33% — 배제 시 풀 급감, 후순위면 신뢰성·풀 양립 |
| season_where | 삭제 (season_fit 으로 이전) | 이중 규칙 소스 금지 |
| 폴백 없음 | fit 컬럼 없으면 SQL 오류 | 숨은 폴백은 파생 누락을 침묵시킴 |
| DB 재커밋 | 허용 (+68MB) | v2 리빌드 전례, LFS 전환은 별도 정비 항목 |
