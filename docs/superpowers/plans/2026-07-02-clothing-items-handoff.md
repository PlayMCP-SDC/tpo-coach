# feat/clothing-items 핸드오프 (2026-07-02)

> 새 채팅 인계용. 이 브랜치의 **원래 목표 → 현재 상태 → 남은 작업**을 한 곳에.
> 브랜치: `feat/clothing-items` (main에서 분기).

## 0. 원래 이번 브랜치에서 하기로 한 일 (내가 처음 정리한 것)

1. **남/여 상의·하의 개별 데이터 수집** → 저장 (처음엔 "API 호출로 저장" 구상)
2. **의상 복합 색상 비율 저장** (저장 후 라이브러리로 색 추출)

### 진행하며 확정된 재해석 (중요)
- **"API로 이미지 긁어 저장"은 폐기** — 커머스 API는 약관상 이미지 저장/재배포 금지(부정경쟁·DB권). 합법 경로 = **다운로드형 라이선스 데이터셋 + 빌드 파이프라인** + **파생(색)만 저장**.
- **데이터 소스 확정 = AI-Hub `dataSetSn=71501` "의류 통합 데이터(착용 이미지, 치수 및 원단 정보)"**.
  개별 의류 12종(상의 9·하의 3), **성별 라벨 O**(분류기 불필요), 색·계절·폴리곤 라벨 O, 550,634장.
  라벨 포맷: `{"dataset":{...}, "annotation":[Polygon], "metadata.model":{gender...}, "metadata.clothes":{type,color,season...}}`.
  ※ 기존 `outfits`(dataSetSn=51, 셋업/코디, 한글키 `스타일·상의`)와 **완전히 다른 데이터셋** → `clothing_items` 별도 테이블·빌더.
- **task 2 색 소스 = `label_color` 채택** — 71501은 착용컷이 많아 픽셀 색추출이 살/조명에 오염(핑크→카키). 라벨색(복합, 예 `White,Blue`)이 더 정확(감사 오라벨률 ~10%). `extract_color`는 런타임 사용자 업로드용으로만. (정밀 색 원하면 front/back 플랫컷에 한해 픽셀 보강 가능)
- **사용자 이미지 입력** = 별도 업로드 페이지에서 URL 변환 → 도구가 URL 소비(별도 트랙, 팀이 진행). PlayMCP AI Chat은 사진 자동 업로드 안 함(image-input.md).

## 1. 현재 상태 — 완료 (커밋됨)

| 커밋 | 내용 |
| --- | --- |
| `d2ad285` | `clothing_items`+`item_colors` 스키마, `ClothingItem` 모델, `db/build_items.py`(71501 적재), `scripts/parse_kfashion_labels.py` |
| `57fc979` | `db/build_item_colors.py`(폴리곤 크롭→extract_colors→item_colors) + 색 소스=label_color 결정 |
| `d522805` | `recommend_bottoms` 도구(상의색→어울리는 하의) + repository `find_bottoms`/`get_item` |

**동작 검증됨**: 71501 Validation 라벨 **12종 전체 55,056건** 적재(스킵 0, 미매핑 색 0 — §2 #3 참고) → `recommend_bottoms("파랑")` → 검정/파랑/주황/회색 하의(무채색·톤온톤·보색 다양성). 테스트 101개 통과, ruff 통과.

### 핵심 파일
- `src/playmcp_server/db/schema.py` — clothing_items, item_colors 테이블
- `src/playmcp_server/db/build_items.py` — 71501 라벨 → clothing_items (색/카테고리/성별/계절 정규화)
- `src/playmcp_server/db/build_item_colors.py` — (옵션) 이미지 색비율 배치
- `src/playmcp_server/db/repository.py` — `find_bottoms`(색별 라운드로빈), `get_item`
- `src/playmcp_server/db/color_rules.py` — `harmony()` (보색/톤온톤/무채색, 16색)
- `src/playmcp_server/tools/bottoms.py` — `recommend_bottoms` 도구
- `src/playmcp_server/models.py` — `ClothingItem`

### 로컬 데이터 위치 (재빌드용)
- 다운로드: `~/Downloads/008.의류 통합 데이터(착용 이미지, 치수 및 원단 정보)/01-1.정식개방데이터/`
  - `Validation/02.라벨링데이터/VL_*.zip` — **12종 전체 확보** (2026-07-02, filekey 466502~466513)
  - `Validation/01.원천데이터/VS_상품_상의_shirt.zip` (shirt 이미지만. 나머지 이미지 미다운)
- 라벨 zip 압축 해제(임시): `/tmp/tpo_label`(shirt), `/tmp/tpo_label_bottom`, `/tmp/tpo_labels_all/`(나머지 10종 — 재압축해제 필요할 수 있음)
- 다운로드 도구: `aihubshell` (`~/Downloads/aihubshell`). `./aihubshell -mode l -datasetkey 71501`(트리·키 불필요). API 키는 `.env` `AIHUB_APIKEY`(오픈 API 이용안내 페이지에서 발급, 이메일 수신).
  ⚠️ **`-mode d` 는 macOS+한글 파일명에서 병합 버그로 0바이트 zip 생성** — 우회: `curl -L -o download.tar -H "apikey:$AIHUB_APIKEY" "https://api.aihub.or.kr/down/0.6/71501.do?fileSn=<filekey,들>"` → `tar -x` → `*.part*` 를 파이썬/cat 으로 직접 병합.

### R2 (준비 완료)
- `.env`에 `R2_ENDPOINT_URL`(계정 e205cb1a68a810e66ca9ad0a6ccf80f0)·`R2_ACCESS_KEY_ID`·`R2_SECRET_ACCESS_KEY`·`R2_BUCKET=tpo-clothing` 채워짐(커밋 금지, gitignore됨). 연결 검증 완료.
- 업로더: `scripts/upload_images.py` (boto3, `--extra upload`). 단 outfits id 기준 — clothing_items용으로 맞춰야.

## 2. 지금 해야 할 작업 (남은 것, 우선순위)

1. ~~**테스트 추가**~~ ✅ **완료 (2026-07-02)** — `tests/test_bottoms.py`(도구, in-memory MCP 세션) + `tests/test_repository.py`(`find_bottoms`/`get_item`, :memory: 시드) + `tests/test_build_items.py`(빌더·정규화).
2. ~~**패키지 `data/clothing.db`에 clothing_items 적재**~~ ✅ **완료 (2026-07-02)** — Validation shirt+bottom 16,216건을 패키지 DB에 적재(outfits 262,544건 보존).
   **빌드 순서 문제 해결됨**: `build_db.py`의 `dest.unlink()` 제거 → 세 빌더(`build_db`/`build_items`/`build_item_colors`)가 각자 `init_schema` 후 **자기 테이블만** 비우고 채움(order-independent, 임의 순서 실행 가능). 회귀 가드: `test_build_preserves_sibling_tables` ×2.
   ⚠️ 단, `CREATE TABLE IF NOT EXISTS`는 구스키마 파일에 컬럼을 추가하지 않음 — schema.py에 컬럼이 늘면 기존 DB 지우고 세 빌더 전부 재실행.
3. ~~**전체 데이터 적재**~~ ✅ **완료 (2026-07-02)** — Validation 12종 전체 55,056건 적재(스킵 0): top 24,450(t-shirt/shirt/sweater/blouse/vest) · bottom 12,350(pants/skirt) · outer 12,356(jumper/jacket/coat/cardigan) · dress 5,900(dress/jumpsuit).
   실측 결과: coat/jacket/jumper/cardigan은 zip 이름만 "상의"고 **type 은 이미 `01outer_*`** → 기존 매핑으로 자동 outer(보강 불필요). **onepiece 만 단일 토큰**(`03-1onepiece(dress)`)이라 `parse_type` 보강. 색 오타 `Orenge`→주황 흡수, `Mixed` 10건은 의도적 color=NULL.
   VL 라벨 zip 12종은 `~/Downloads/008...`/Validation/02.라벨링데이터/ 에 보관(재빌드용). ⚠️ aihubshell 은 macOS+한글 파일명에서 병합 버그(0바이트) — curl 직접 다운로드 + 수동 병합으로 우회(API 키 `.env`의 `AIHUB_APIKEY`).
4. ~~**R2 이미지 업로드 + `--url-base`**~~ ⛔ **라이선스 게이트 실패 (2026-07-02) — 진행 금지**
   AI-Hub 이용정책([usagepolicy](https://aihub.or.kr/intrcn/guid/usagepolicy.do)) 실측: ① "승인을 받지 않은 다른 법인·단체·개인에게 **열람하게 하거나** 제공·양도·대여·판매 금지" — 공개 버킷 = 열람 제공. ② "인공지능 학습모델의 **학습용으로만** 사용". ③ 위반 시 이용 중지·환수·폐기 요구 가능.
   → **원본 이미지 공개 호스팅 불가.** §0의 "파생(색·메타데이터)만 저장" 경로가 최종 확정. 도구는 텍스트 추천으로 동작(이미지 없음). `clothing_items.image_url` 은 객체 키로 유지(도구는 http 시작일 때만 이미지 표시라 무해).
   ⚠️ **팀 공유 필요**: outfits(K-Fashion, dataSetSn=51) 이미지 262,544장이 이미 공개 R2(`pub-15ec...r2.dev`)에 호스팅 중 — 동일 정책 위반 소지. 팀 차원 결정 필요(비공개 전환 / NIA 협의 / 유지 리스크 감수). tpo-clothing 버킷의 테스트 객체 `items/4193.jpg`(71501 원본 1장)도 삭제 권장.
   **결정 (2026-07-02)**: clothing_items 는 **텍스트 추천 유지**로 확정(이미지 미표시). 이미지 표시 여부는 팀 논의 후 재검토 — 선택지: ① 리스크 감수(기존 outfits 와 동일 방식) ② NIA/수행기관 승인 문의(02-6244-0773) ③ 파생 색상 스와치 이미지로 대체.
5. **PR** `feat/clothing-items` → main.
6. (옵션) `extract_color` → `recommend_bottoms` 체이닝은 둘 다 도구로 있어 LLM이 이어 호출 가능(별도 코드 불필요).

## 3. 재현 명령 (새 세션 참고)
```bash
# clothing_items 적재 (라벨 디렉토리들 → DB)
uv run python -m playmcp_server.db.build_items <labeldir>... --dest /tmp/clothing.db
# 도구 동작 확인 (in-memory)
CLOTHING_DB_PATH=/tmp/clothing.db uv run --extra dev python -c "..."  # recommend_bottoms 호출
uv run ruff check . && uv run pytest -q
```

## 4. 관련 문서
- `docs/idea/features.md` (기능 카탈로그·도구 매핑), `docs/idea/image-input.md` (이미지 입력 결론),
  `docs/idea/delivery-plan.md` (범위·일정·역할, 7/9 등록 데드라인), `docs/README.md`(SSOT 요약),
  `docs/superpowers/specs/2026-06-30-clothing-metadata-db-v2-design.md` (v2 설계).
