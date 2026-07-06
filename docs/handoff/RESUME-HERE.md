# 이어서 작업 (2026-07-06 방식 통일 결정 반영)

## 결정 — 단품 이미지는 팀원 방식(독립 카탈로그)으로 완전 통일

2026-07-06 jamin 결정. PR #21(내 clothing.db 연동)과 PR #24(팀원 독립 카탈로그)가
같은 날 둘 다 main 에 머지되어 방식이 공존했고, **팀원 방식으로 전면 통일**하기로 함.

- **원칙**: 파일명이 곧 스키마(`{part}_{type}_{color_slug}_{variant}.png`).
  clothing.db(71501/outfits)는 단품 카탈로그에 쓰지 않는다. 설계:
  `docs/superpowers/specs/2026-07-06-items-top-outer-gen-design.md`
- **러너**: `scripts/run_items_gen_cuda.py`(팀원, main)로 단일화. 내가 브랜치에만
  두었던 `scripts/run_item_gen_cuda.py` + 테스트는 **폐기**(머지 안 함) — 팀원 러너가
  기능 동등 + AI 고지 PNG 메타데이터까지 있어 상위호환. 두 러너 모두 매니페스트의
  `filename/seed/prompt` 컬럼만 소비하므로 mflux 러너(`scripts/run_item_gen.py`)도
  팀원 매니페스트와 그대로 호환(로컬 파일럿용).
- **규약 정렬**: 하늘색 슬러그는 팀원 표기 **`skyblue`** 채택(내 쪽은 `sky-blue`였음).
  기존 하의 83장엔 하늘색이 없어 실충돌 0건 — 앞으로 보충할 때 `skyblue`로.
- 내 방식 문서·매니페스트(`item-image-guide.md`, `manifest_top/outer/dress.csv`)는
  이 커밋에서 제거/대체됨. 하의 83장 기록은 아래 "하의 카탈로그 기록" 참고.

## 다음 할 일 (순서대로)

1. ✅ **상의·아우터 320장 생성 완료** (2026-07-06, jamin 런팟 A5000, ~5.4초/장).
   16색×20장 완전 균등, 파일명/무결성 검사 통과, 로컬 마스터
   `~/DressUp-items/imgs/items/`에 병합 완료(총 403장 = 하의83+상의160+아우터160).
   `top_top_navy_sleeveless`(한 프레임에 2벌)는 `--seed-offset 1`로 재생성·교체 완료.
   `outer_vest_red_normal`은 재생성해도 조끼가 아닌 원피스로 나옴 — **"vest" 프롬프트가
   red/navy 등 일부 색에서 원피스로 새는 체질적 약점**(black/beige vest는 정상). 1장이라
   방치. 서빙 이관 때 vest 프롬프트에 "waistcoat, buttoned front" 등 보강 검토.
2. ✅ **R2 업로드 완료** (2026-07-07). 신규 상의·아우터 320장을 PNG→WebP 변환해
   `tpo-clothing/items/*.webp` 업로드·검증(버킷 items/ = 404개: 하의83+상의160+아우터160
   +`4193.jpg` 옛 테스트 잔재 1). 하의 83장은 이미 올라가 있어 재업로드 생략.
   ⚠️ 잔재 `items/4193.jpg`는 규약 밖이라 서빙 무해 — 정리 여부는 jamin 판단.
   ⚠️ **R2 토큰 롤 권장** — 업로드용 Secret 이 채팅에 평문 노출됨. 다음 생성 배치
   전까지 R2 쓰기가 필요 없으니 지금 Cloudflare 에서 재발급해도 무방.
2-b. ✅ **tpo-clothing 공개 URL 확정** (2026-07-07):
   **`https://pub-7c064d244eba466f91a26ad935d358ff.r2.dev`** (jamin 계정 e205cb1a).
   end-to-end 검증: 하의·상의·아우터 403장 전부 이 URL 로 200/image/webp 서빙 확인.
   ⚠️ **버킷 2개 구분(혼동 금지)**:
   - `pub-7c06…` = **tpo-clothing** = 단품(bottom/top/outer) 이미지. **아이템 서빙은 이 URL.**
   - `pub-15ec…` = outfits/DB 배포 버킷(다른 계정). `db_manifest.json` DB 다운로드가 여기.
     신규 상의는 이 버킷에 **없음(404)** — 절대 아이템 url-base 로 쓰지 말 것.
   ⚠️ **코드 수정 지점**: `src/playmcp_server/db/apply_item_images.py` 의 `--url-base`
     기본값이 `pub-15ec…`(outfits)로 잘못 박혀 있음 → 아이템 서빙 반영 시 반드시
     `pub-7c06…`으로 지정/수정. (scan-DB 이관에서 처리)
3. **스캔-DB 빌더** (설계문서의 "범위 밖 후속", 이미지 생성 뒤 진행):
   `items/` 폴더 파일명 파싱 → 하의 DB 1개 + 상의 DB 1개(아우터 포함).
   하의 83장(`bottom_{pants|skirt}_{color}_{short|mid|long}.png`)도 같은 4토큰
   구조라 그대로 포섭됨 — part별 4번째 토큰 의미만 다름(하의=기장, 상의=소매,
   아우터=길이).
4. **서빙 이관** — 단품 추천을 스캔-DB 기반으로 재편. 이때 clothing.db 연동 경로
   (`src/playmcp_server/db/apply_item_images.py`, `build_item_manifest.py`) 제거.
   ⚠️ 그 전까지는 recommend_bottoms 가 clothing.db 로 서빙 중이므로 **미리 지우면
   서빙 깨짐** — 이관과 같은 PR 에서 제거할 것.
5. **커버리지 보강(전부 미룸 — 서빙에서 실제 구멍 드러나면 한 배치로 몰아서 생성)**:
   ① 원피스(dress) — 팀원 조합표에 없음(내 매니페스트엔 22장 있었음).
   ② 하의 4색 보충(남색·하늘색·청록·카키, 16색 기준 맞춤).
   ③ 반팔 니트·후드 — 2026-07-06 "지금 안 넣음" 결정. 반팔 수요는 tshirt/shirt/blouse
      short(48장)로 충족, 반팔 니트/후드는 드문 품목이라 투기성. 서빙에서 진짜 필요로
      드러나면 ①②와 같이 생성. (지금 반팔 있음: tshirt·shirt·blouse × 16색.)

## 완료된 것

- **하의 트랙(내 방식으로 완결, 유효)**: 83장 생성(팬츠·스커트×12색×숏/미디/롱)·
  불량 교정·R2 WebP 업로드·DB 반영·recommend_bottoms 검증. 로컬 마스터
  `~/DressUp-items/imgs/items/`.
- **상의·아우터 320장(팀원 방식) 완결**: `build_items_manifest.py` 320행 →
  런팟 A5000 diffusers 배치(torch 2.6.0+cu124, ~5.4초/장) → 콘택트시트 전수 검사 →
  로컬 마스터 병합. 검증 조합·함정은 `runpod-guide.md` 참고. **R2 업로드부터가 남음.**

## 하의 카탈로그 기록 (스캔-DB 빌더 참고용)

- 파일명: `bottom_{pants|skirt}_{색슬러그}_{short|mid|long}.png` — 12색
  (16색 중 남색·하늘색·청록·카키 없음). 시드 = `sha256(파일명 키)[:8]`.
- 프롬프트 화풍은 팀원 템플릿과 동일 계열(ghost mannequin 제품샷) — 상의·아우터와
  화풍 일관 확인됨.
- mflux 함정: 모델 다운로드 중단 시 `.incomplete` 캐시가 남아 노이즈 이미지 생성
  → `snapshot_download` 로 완결 후 재생성.

## RunPod 상태

- jamin pod `promising_maroon_leopard`(RTX A5000) = **Stopped**(GPU 과금 0,
  볼륨 50GB $0.014/hr). 모델 33GB 볼륨에 캐시됨 — 재시작하면 바로 생성 가능.
  **320장 본생성에 이 pod 를 쓴다**(jamin 담당) → 생성·회수 끝난 뒤 Terminate.
- CUDA 파일럿(블라우스 2장) 품질 검증 완료 — 맥 mflux 와 동급, ~5초/장(A5000).

## 미해결 (통일 결정과 별개)

- 스타일→색 매핑(`style_colors.py`) 값 잠정 — 팀원 outfits 색분포로 교체 예정.
  단, 서빙 이관(위 4번)으로 이 모듈 자체가 사라질 수 있으니 이관 방향 정한 뒤 판단.

## 블로그 (별개 작업)

- `~/blog-drafts/velog-ai-product-images.md` + `~/blog-drafts/images/`.
  "로컬 vs 클라우드 GPU 600배" 교훈 추가 여지.

## 참고

- 로컬 자산: `~/DressUp-items/`(clothing.db+length, 매니페스트, 하의 83장),
  `~/runpod-upload/`(구 스크립트·매니페스트 — 폐기 방식이라 참고만)
- 라벨 원본 삭제됨 → 재빌드 시 curl 직접 다운로드(AIHUB_APIKEY, filekey 466502~466513)
- 폐기된 내 브랜치: `feat/clothing-item-images`(로컬) — 미머지 커밋 2개(러너+핸드오프)는
  이 문서로 대체됨. 로컬 브랜치 삭제해도 됨.
