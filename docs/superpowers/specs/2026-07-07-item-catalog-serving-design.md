# 단품 이미지 카탈로그 서빙 설계 (독립 카탈로그 · clothing.db 미사용)

> 2026-07-07. 생성 완료된 단품 AI 제품샷(하의 83 + 상의·아우터 320 = 403장)을
> **파일명을 원천으로 하는 독립 카탈로그**로 서빙한다. 팀원 설계문서
> `2026-07-06-items-top-outer-gen-design.md` 의 "범위 밖(후속)" 항목을 구현한다:
> **하의 DB 1개 · 상의 DB 1개(아우터 포함), clothing.db 미사용, 추천 도구 연결.**

## 배경 · 결정

- 단품 이미지 생성·검증·R2 업로드 완료(`RESUME-HERE.md`). 이미지는 jamin R2 버킷
  `tpo-clothing`(`pub-7c064d244eba466f91a26ad935d358ff.r2.dev`)에 `items/<이름>.webp`.
- 파일명 규약 = 데이터 단일 출처: `{part}_{type}_{color_slug}_{variant}.png`
  (예: `bottom_pants_black_long`, `top_tshirt_navy_short`, `outer_coat_beige_long`).
- **결정(2026-07-07, jamin)**: 팀원 문서 방향(독립 카탈로그)으로 간다. clothing.db
  (71501 55k 실물 garment)는 **쓰지 않는다**. 팀원의 `apply_item_images`(clothing.db
  조합 기반)와는 파일명 체계가 달라 붙지 않으므로, 별도의 카탈로그 서빙을 만든다.

## 구조 — 갈아끼울 지점은 repository 한 곳

팀원의 `recommend_bottoms`/`recommend_tops`(tools/bottoms.py)는 색 로직(5버킷)을 모두
처리하고 실제 아이템은 **`repository.find_bottoms` / `find_tops`** 에서만 가져온다.
따라서 **이 두 메서드의 데이터 소스만 독립 카탈로그로 바꾸면 도구 코드는 무수정**으로
403장을 서빙한다.

```
① 카탈로그 빌더 (신규)
   items 파일명 스캔 → 파싱 → 카탈로그 DB 2개
     하의 DB (bottom_*)         : 83행
     상의 DB (top_* + outer_*)  : 320행  ← 아우터 포함
   각 행: category, subcategory(=type), color(한글16색), variant, gender, image_url

② repository: find_bottoms → 하의 DB, find_tops → 상의 DB 조회
   (55k clothing_items 대신 깨끗한 AI 카탈로그)

③ tools/bottoms.py (recommend_bottoms/tops): 무수정
```

## 컴포넌트

### 1) 카탈로그 빌더 — `scripts/build_item_catalog.py` (신규)

- **입력**: 로컬 마스터 `~/DressUp-items/imgs/items/*.png`(파일명이 원천). 이미지
  바이트는 안 읽고 **파일명만** 파싱한다.
- **파싱**: `stem.split("_")` → `[part, type, color_slug, variant]` (색 슬러그는 항상
  단일 토큰 — 검증됨). 규약 위반(4토큰 아님)은 스킵 + stderr 경고.
- **필드 도출**:
  - `category` = part (`bottom`|`top`|`outer`)
  - `subcategory` = type (`pants`,`skirt` / `tshirt`,`shirt`,`blouse`,`knit`,`hoodie`,
    `top`,`bratop` / `coat`,`cardigan`,`padding`,`jacket`,`jumper`,`vest`,`zipup`)
  - `color` = 슬러그 → 한글 16색 역매핑(`SLUG_TO_KR`, `skyblue`→하늘색 포함)
  - `variant` = 그대로 보존(하의 short/mid/long, 상의 long/short/sleeveless,
    아우터 normal/long) — 표시·향후 필터용
  - `gender` = `공용` 고정(파일명에 성별 없음 — 아래 "성별" 참고)
  - `image_url` = `{URL_BASE}/items/{stem}.webp` (URL_BASE 는 인자, 기본 pub-7c06)
  - `id` = stem (전역 고유)
- **출력**: 2개 SQLite 파일(`--out-bottoms`, `--out-tops`). 스키마는 최소
  (`catalog_items` 테이블: id, category, subcategory, color, variant, gender,
  image_url). soft-delete 불필요(스캔이 원천 — 재빌드가 곧 갱신).
- **재현성**: 순수 파일명 파생 → 재실행 = 동일 산출.

### 2) repository — 카탈로그 백엔드

> ⚠️ **clothing.db 를 제거하지 않는다.** outfits 추천 도구
> (`recommend_outfits_by_style`/`_by_situation` → `find_outfits`/`sample_outfits`/
> `get_outfit`)는 **여전히 clothing.db 의 `outfits` 테이블**을 쓴다. "clothing.db
> 미사용"은 **단품(items) 조회에 한정**한다. 따라서 repository 는 **clothing.db(outfits용)
> + 카탈로그 DB 2개(items용)를 함께** 연다.

- `find_bottoms(colors, gender, limit)` → 하의 카탈로그 DB,
  `find_tops(colors, gender, limit)` → 상의 카탈로그 DB 로 **소스만 전환**.
  `find_outfits`/`sample_outfits`/`get_outfit` → clothing.db `outfits` **무변경**.
- 조회 로직은 기존 `_find_by_category_and_colors` 와 동일(색별 라운드로빈,
  `ORDER BY RANDOM()`). 카탈로그 DB 에는 `outfits` 테이블이 없으므로, items 조회만
  카탈로그 연결로 라우팅한다(구현: 카탈로그 전용 커넥션 보관).
- `gender` 인자는 카탈로그가 전부 `공용`이라 사실상 무필터(모두 통과). 시그니처는
  유지(도구 무수정).
- 반환 타입은 기존 `ClothingItem`(models.py) 재사용 — 없는 컬럼은 None.
- **경로 설정**: 환경변수(`ITEM_CATALOG_BOTTOMS_PATH`,`ITEM_CATALOG_TOPS_PATH`) 또는
  패키지 data/ 기본값. read-only 연결.

### 3) 도구 — 무수정

`recommend_bottoms`/`recommend_tops`(tools/bottoms.py), 색버킷(color_rules.py),
`extract_color`(color.py) 전부 그대로. repository 반환 소스만 바뀐다.

## 데이터 배포

카탈로그 DB 2개는 파일명 파생이라 작고(403행) 라이선스 이슈 없음.
- 빌더가 산출 → **패키지 `data/` 에 커밋**하거나(가장 단순, R2 의존 없음),
  이미지 갱신 시 재빌드. clothing.db 처럼 R2 배포하지 않는다(독립·경량).
- (대안: 커밋한 파일명 매니페스트에서 서버 기동 시 in-memory 빌드 — 구현 단계에서
  택1. 기본은 커밋된 DB 2개.)

## 색 · 성별 처리

- **색 역매핑** `SLUG_TO_KR`: `black→검정 … skyblue→하늘색 … beige→베이지`(16색).
  하의는 12색(남색·하늘색·청록·카키 없음), 상의·아우터는 16색 — 카탈로그는 존재하는
  파일만 담으므로 자연히 반영.
- **성별**: 파일명에 없음 → 전부 `공용`, gender 필터 무필터. 명백한 여성 전용
  (bratop 등) 세분화는 **YAGNI — 필요해지면 그때**. spec 상 기본은 무시.

## 테스트

- 빌더: 임시 파일명 세트 → 파싱/역매핑/2-DB 분할 검증(아우터가 상의 DB로),
  규약 위반 스킵, 색 역매핑 엣지(skyblue).
- repository: 소형 카탈로그 fixture → find_bottoms/find_tops 색 필터·라운드로빈·limit.
- 도구: 기존 test_bottoms.py 가 카탈로그 fixture 로도 통과하는지(무수정 확인).
- in-memory transport 통합 테스트(기존 패턴): recommend_bottoms/tops 가 카탈로그
  이미지 URL(pub-7c06)·AI 고지문을 렌더.

## 범위 밖 / 후속

- **팀원 코드 접점**: repository(find_bottoms/find_tops)는 팀원도 손대는 공유 파일.
  본 작업은 브랜치에서 완성하되 **main 머지는 팀원과 조율 후**(팀원의 clothing.db
  경로를 카탈로그 경로로 대체하는 것이므로).
- 원피스(dress) 카탈로그, 하의 4색 보충, 반팔 니트/후드 — 이미지 미생성. 별건.
- 성별 세분화, variant 기반 필터 — 필요 시.

## 검증(수용 기준)

- [ ] 빌더가 403장 → 하의 DB 83행 · 상의 DB 320행(아우터 160 포함) 생성.
- [ ] `recommend_bottoms("검정")` / `recommend_tops("남색")` 가 카탈로그 이미지
      (pub-7c06 URL) + 5버킷 그룹 + AI 고지문 렌더, clothing.db 미접근.
- [ ] `uv run ruff check .` · `uv run pytest` 통과.
