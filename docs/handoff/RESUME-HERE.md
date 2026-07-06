# 이어서 작업 (2026-07-06 컨텍스트 리셋 인계)

## 지금 막힌 지점 — 팀원 PR #24 vs 내 PR #21 방식 충돌

팀원(seodduu)이 **개별 의류 이미지 생성을 자기 방식으로 새로 만들어 PR #24로 main에 머지**함.
내 방식(PR #21, 브랜치 `feat/clothing-item-images`, OPEN)과 **겹치고 방식이 다름**. 이 충돌을
어떻게 정리할지 정하는 게 다음 할 일. **아직 결정 안 됨.**

### 두 방식 차이 (핵심)
| | 내 것 (PR #21) | 팀원 것 (PR #24, main 머지됨) |
|---|---|---|
| 파일 | `db/build_item_manifest.py`, `scripts/run_item_gen.py`(mflux), `scripts/run_item_gen_cuda.py`, `db/apply_item_images.py` | `scripts/build_items_manifest.py`, `scripts/run_items_gen_cuda.py` |
| 데이터 출처 | **clothing.db** distinct(category,subcategory,color,length) | **조합표 하드코딩**(DB 불필요) |
| 커버 | 하의 완료(83장) + top/outer/dress 핸드오프 매니페스트 | 상의 7종+아우터 7종 ×16색 = 320장 |
| 파일명 규약 | `{category}_{subcategory}_{color}_{length}.png` (예 bottom_pants_black_long) | `{part}_{type}_{color}_{variant}.png` |
| 축 | 전 종류 length(숏/미디/롱) | 상의=소매축, 아우터=길이축 |
| CUDA 러너 | 있음(내가 추가) | 있음(중복!) |

⚠️ **파일명 규약이 달라서** 내 `apply_item_images`(DB row→이미지 매칭)가 팀원 이미지를 못 찾음.
서빙 통합하려면 규약 통일 필요. → **사람이 방식 결정할 사안**(어느 쪽으로 통일? 합칠지?).

### 다음 세션 첫 할 일
1. 팀원 스크립트 실제로 읽고 비교: `git show origin/main:scripts/build_items_manifest.py`,
   `git show origin/main:scripts/run_items_gen_cuda.py`, 설계문서
   `docs/superpowers/specs/2026-07-06-items-top-outer-gen-design.md`
2. 내 PR #21과의 겹침/차이 정리해 jamin 에게 보고 → 방식 통일 방향 결정
3. 결정 후: 서빙 통합(파일명 규약, apply_item_images), 상의 이미지 생성

## 완료된 것 (하의 트랙)
- 하의 83장 생성(팬츠·스커트×12색×숏/미디/롱, 기장 반영)·불량3장 교정·R2 WebP 업로드·DB 반영·recommend_bottoms 검증
- R2 `tpo-clothing/items/*.webp` 83개(하의). 로컬 마스터 `~/DressUp-items/imgs/items/`
- PR #21 = 하의 파이프라인+기장+스타일뼈대+CUDA러너+핸드오프. **main force-push 후 rebase 완료, OPEN**

## RunPod 상태
- Pod `promising_maroon_leopard`(RTX A5000) = **Stopped**(GPU 과금 0, 볼륨 50GB만 $0.014/hr).
  모델 33GB 볼륨에 있음. 재시작하면 바로 생성 가능. CUDA 파일럿(상의 블라우스 2장) 품질 검증 완료(맥과 동급, ~5초/장).
- 며칠 안 쓸 거면 Terminate 고려.

## 미해결 (하의 포함)
- **tpo-clothing 공개 URL 미확정** — 서빙 image_url 이 placeholder(`pub-TPO-CLOTHING.r2.dev`). Cloudflare Public Development URL 확인 후 `apply_item_images --url-base <실제>` 재적용 필요.
- 스타일→색 매핑 값 잠정(팀원 outfits 색분포로 교체 예정)

## 블로그 (별개 작업)
- `~/blog-drafts/velog-ai-product-images.md` + `~/blog-drafts/images/`(파이프라인도·추천목업·콘택트시트 등). "로컬 vs 클라우드GPU 600배" 교훈 추가 여지.

## 참고
- 로컬 자산: `~/DressUp-items/`(clothing.db+length, 매니페스트, 하의 이미지 83), `~/runpod-upload/`(스크립트·매니페스트)
- 라벨원본 삭제됨 → 재빌드시 curl 직접다운(AIHUB_APIKEY, filekey 466502~466513)
