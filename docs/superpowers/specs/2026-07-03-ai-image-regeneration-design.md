# AI 생성 이미지로 서빙 이미지 전면 교체 — 설계

> 작성일: 2026-07-03
> 상태: 설계 확정 · 파이프라인 구현 완료 · 본 생성(야간 배치) 대기
> 관련: [DB v2 설계](2026-06-30-clothing-metadata-db-v2-design.md) §8 라이선스 게이트의 해소.

## 1. 배경 — 왜 교체하는가

- **AI Hub K-Fashion 원천 이미지는 모델 학습 전용.** 버킷 공개 서빙(3자 노출)은
  재배포에 해당해 저작권 리스크가 있다 (v2 설계 §11 확인 항목의 결론).
- `clothing_items` 의 이미지도 동일 — 출처가 AI Hub "의류 통합 데이터(008)"라
  같은 제약을 받는다.
- 실사진 대체재(무료 스톡 등)를 조사한 결과, 저작권을 해결해도 **초상권(model
  release) 미보장** 문제가 남고, 23종 스타일·전신 셋업을 커버하는 상업 허용
  데이터셋은 존재하지 않는다 (DeepFashion·Fashionpedia 등 전부 연구 전용/권리 미보유).

→ **결론: 이미지를 AI 로 직접 생성한다.** 한국 저작권법상 AI 산출물은 제3자
저작권 주장 대상이 아니고, 얼굴 미노출 프레이밍으로 초상권 유사 이슈도 차단.
단, **AI 기본법(2026.1 시행)에 따라 서비스에서 AI 생성물 표시 필요.**

## 2. 핵심 결정

| 결정 | 내용 | 근거 |
| --- | --- | --- |
| 생성 모델 | **Z-Image-Turbo** (Alibaba Tongyi, 6B) | Apache 2.0(상업 가능), 9스텝 고속, M5 Pro 48GB 로컬 실행 가능 (peak ~31GB), 실측 품질 우수 |
| 실행 환경 | **로컬 M5 Pro 야간 배치** (mflux/MLX) | 실측 ~40초/장. 무료 Colab T4 는 속도 이득 없고 세션 관리 부담. 필요 시 Kaggle(주 30 GPU시간)로 이식 가능 |
| 물량 | **style×season 셀당 ≤33행, 총 1,742장** (봄가을 755 · 여름 503 · 겨울 484) | 추천은 셀별 무작위 3~10장 표본이므로 셀당 ~33이면 체감 충분. 26만 행 전체 불필요. 봄가을을 먼저 순회해 간절기(중립 프롬프트) 룩이 풀의 중심이 되게 함 |
| 프롬프트 소스 | **DB 행(앵커) + 라벨 JSON 보강(하이브리드)** | DB 는 카드 표기·계절 필터의 기준이지만 색상이 없음. 라벨(색상·프린트·넥라인·핏)은 DB 의 상위집합이라 모순 없음. 조인 키 = id(이미지식별자=라벨 파일명) |
| 표본 다양성 | **색 가중 표본**(덜 뽑힌 색 우선, 무채색군 ~42%) + **거친 룩 시그니처 중복 제거**(스타일+카테고리+색상+프린트) + **겨울 셀 아우터 쿼터 75%**(실측 64% — 데이터 천장) | 원본이 흰/검/베이지에 쏠려 있고, 동일 코디의 연속 촬영컷이 많으며, 겨울 룩의 절반이 니트 단독(실내룩)이라 각각 보정 |
| 성별 | 원피스·스커트·블라우스·브라탑 → 여성 고정, 중립 구성은 남/여 교대 배정 | K-Fashion 에 성별 라벨 없음. 이미지를 새로 만들므로 분류기 파생 불필요 — **지정하면 됨** |
| 프레이밍 | **정면 100%** — 목 아래~신발까지 전신, 얼굴 미노출 | 초상권 유사성 차단 + 카드 시인성. "entire outfit fully visible including footwear" 없으면 무릎에서 잘림(실측) |
| DB 재작성 | 생성 표본만 남긴 경량 DB + 슬롯별 색상 컬럼 추가 | 미생성 행은 서빙 불가하므로 제거. `top/bottom/outer/dress_color` (16색 정규화) 신설 |

## 3. 파이프라인

```
① build_gen_manifest.py  (scripts/)
   clothing.db 셀 균형 표본(fit>=1, 1군 우선, is_complete=1)
   + 라벨 JSON 조인(색상·서브색상·프린트·넥라인·핏)
   + 성별/프레이밍 배정 + 영어 프롬프트 + 16색 정규화
   → Ai-image/manifest.csv (1,434행)

② run_gen_batch.py  (scripts/, mflux 파이썬으로 실행)
   모델 1회 로드 → 매니페스트 순회 생성 (재개 안전: 기존 파일 스킵)
   → Ai-image/<스타일>/<계절>/<성별>_<view>_<id>.png

③ 스팟체크 → 불량 재생성 (해당 파일 삭제 후 ② 재실행)

④ R2 업로드 + 경량 clothing.db 재빌드 (manifest 의 색상 컬럼 반영)  ← 미구현
```

실행 명령 (야간 배치, 잠자기 방지):

```bash
caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
  tpo-coach/scripts/run_gen_batch.py \
  --manifest /Users/doo._.hyun/Study/Project/DressUp/Ai-image/manifest.csv \
  --outdir   /Users/doo._.hyun/Study/Project/DressUp/Ai-image
```

## 4. 프롬프트 설계 (파일럿 9장에서 검증된 규칙)

- 템플릿: `full body fashion lookbook photograph, Korean {style} style {season} outfit:
  {슬롯별 조각들}. {프레이밍}, plain light grey studio background, ...`
- 슬롯 조각 = `색상 + 핏 + 기장 + 소매 + 소재 + 프린트 + 카테고리 (+넥라인, +서브색상 액센트)`
- **`우븐`은 소재 단어에서 생략** — "woven" 직역 시 라탄 짜임으로 오해석됨 (파일럿 #2)
- **"35mm photo" 금지** — 필름 테두리 아티팩트 유발 (파일럿 정면 #2). negative prompt
  에 `film border, photo frame, text, watermark, multiple people, face close-up` 지정
- 색상 매핑: 라벨 21색 → 프롬프트용 영어 + DB 용 16색 이중 매핑 (`COLOR_EN`/`COLOR_16`)

## 5. 남은 작업

- [x] 본 배치 시작 (2026-07-03 저녁, 1,742장 ~27h+, 재개 가능 — `Ai-image/batch.log`)
- [ ] 스팟체크 기준 정의: 구성 불일치·색 불일치·기형 → 삭제 후 재생성 (시드는 id 해시라
      동일 재생성 시 negative/시드 오프셋 필요)
- [ ] `clothing_items` 용 제품샷 파이프라인 (front/back 상품 사진 — 사람 없음, 더 단순)
- [ ] R2 업로드 스크립트 + 경량 DB 빌드 (`image_url` 교체, 색상 컬럼, 미생성 행 제외)
- [ ] 서비스 응답/안내문에 "AI 생성 이미지" 표시 (AI 기본법)
- [ ] (선택) K-Fashion 라벨 메타데이터의 서비스 내 활용 범위 AI Hub 문의
