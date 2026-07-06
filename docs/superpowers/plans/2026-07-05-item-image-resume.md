# 개별 의류 이미지 파이프라인 — 재개 노트 (2026-07-05 일시정지)

> 브랜치 `feat/clothing-item-images`. 내일 이어서 하기 위한 상태 스냅샷.

## 지금까지 (커밋 완료, 브랜치에 안전)

`git log --oneline origin/main..HEAD` 상단 9개:
- 이미지 파이프라인 6태스크 (매니페스트→배치러너→서빙반영→업로드→AI고지) + 계획서
- `4c46f19` 기장(length) 필터 메타 — clothing_items 에 숏/미디/롱
- `1d93446` 스타일→대표색 매핑 뼈대 (style_colors, 잠정값)

테스트 189 통과, ruff 통과. **워킹트리 clean.**

## 환경 (재부팅해도 유지됨)

- **mflux + Z-Image-Turbo**: `~/.local/share/uv/tools/mflux/bin/python` (설치됨). 모델 가중치 `~/.cache/huggingface/hub/models--Tongyi-MAI--Z-Image-Turbo` (완비, 재다운로드 불필요). ⚠️ 생성 속도 ~700초/장 (RAM 24GB 스왑) — 다른 앱 끄면 빨라질 수 있음.
- **파이프라인 자산**: `~/DressUp-items/` (⚠️ /tmp 에서 옮김 — 재부팅 안전)
  - `clothing.db` — 55,056 아이템 + length 컬럼 재빌드본
  - `manifest_bottom.csv` — bottom 24행 매니페스트
  - `imgs/items/*.png` — **bottom 24/24 완료** (팬츠 12색 + 스커트 12색)

## 진행 완료 (2026-07-05 이어서)

- ✅ bottom 24장 생성 완료 (실패 0)
- ✅ R2 업로드: WebP 24장 → `tpo-clothing/items/*.webp` (8.7MB→300KB, 97%↓)
- ✅ `apply_item_images` 로 하의 12,350행 image_url 갱신 → `recommend_bottoms` 이미지+AI고지 렌더 검증(로컬)
- ⚠️ **남은 1건: tpo-clothing 버킷 실제 공개 URL** — 검증은 placeholder(`pub-TPO-CLOTHING.r2.dev`)로 함.
  Cloudflare R2 → tpo-clothing → Settings → Public Development URL 확인/활성화 후,
  진짜 서빙 DB 에 `apply_item_images --url-base <실제URL>` 재적용 필요.

## 방향 전환 (2026-07-05) — 기장을 이미지 축으로 추가

팀원 요청: 색만이 아니라 **기장별로도** 이미지 구분(바지/치마 긴·짧은). 커밋 `09263ce`
(item_key/item_prompt/iter_manifest_rows/apply 에 length 파라미터, 192 테스트 통과).

- **새 매니페스트**: `~/DressUp-items/manifest_bottom.csv` = **83행** (기장별 72 + 기장NULL 대체 11)
- **재생성 중**: 색만 24장(구버전) 로컬 삭제, 83장(기장 포함) 새로 생성. jamin 맥 ~600초/장
  = ~13h (정상 가중치로 고정, 스왑 아닌 순수 연산). 빨리 하려면 팀원 맥(~40초).
- **⚠️ R2 정리 대기**: `tpo-clothing` 에 **구버전 webp 24개**(색만, `bottom_pants_black.webp` 등)가
  orphan 으로 남아있음 → **신버전(기장 `_short/_mid/_long`) 업로드 시점에 함께 삭제**하기로 함.
- 신버전 업로드 후 `apply_item_images` 재적용(기장 키) + 서빙 URL 확정.

## 내일 이어서 할 일

### 1. bottom 배치 재개 (8/24 → 24/24) — 재개 안전(있는 파일 스킵)
```bash
cd ~/projects/MCP/tpo-coach
caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
  scripts/run_item_gen.py \
  --manifest ~/DressUp-items/manifest_bottom.csv \
  --outdir ~/DressUp-items/imgs
# 남은 16장 → ~700초/장이면 ~3시간. 백그라운드 권장.
```

### 2. (선택) 다른 카테고리도 생성 — 전체 154장
```bash
# top/outer/dress 매니페스트 (카테고리 생략 = 전체)
uv run python -m playmcp_server.db.build_item_manifest \
  --db ~/DressUp-items/clothing.db --out ~/DressUp-items/manifest_all.csv
# 그 뒤 run_item_gen 로 생성
```

### 3. 업로드 → 서빙 반영 → 확인 (24장 다 나온 뒤)
```bash
uv run --extra upload python scripts/upload_item_images.py --images-dir ~/DressUp-items/imgs
# 팀원의 build_serving_db 산출물(또는 clothing.db)에 반영
uv run python -m playmcp_server.db.apply_item_images \
  --db <서빙 clothing.db> --images-dir ~/DressUp-items/imgs
# 확인
CLOTHING_DB_PATH=<서빙 db> uv run --extra dev python -c "..."  # recommend_bottoms
```

### 4. PR 정리
`feat/clothing-item-images` → main (이미지 파이프라인 + 기장 + 스타일 뼈대 묶어서).
아직 origin 에 push 안 함 — 로컬 커밋만 있음.

## 팀원과 협의 (대기 중)

1. **스타일→대표색 확정 데이터**: 팀원이 outfits 로 "스타일별 (색→등장수)" 집계 제공 → `style_colors.STYLE_ACCENT_COLORS` 잠정값 교체. (도출 절차: `style_colors.py` 하단)
2. **스타일은 71501 개별 의류 라벨엔 없음** 공유 (근거: 원본 라벨 실측). 개별 아이템은 스타일→대표색 번역 우회, 코디는 팀원 쪽 진짜 스타일 라벨.
3. **추천 로직**에 색+기장+스타일 필터 얹기 — 팀원의 추천 시나리오 확정 후.

## 주의점 (리뷰/실측에서 나온 것)

- 스키마 변경 시 기존 clothing.db 는 **지우고 재빌드**(CREATE TABLE IF NOT EXISTS 는 컬럼 추가 안 함).
- 서빙 이미지는 로컬 PNG 마스터 → R2 는 WebP(용량 90%↓). URL 확장자 `.webp`, 로컬 존재확인은 `.png`.
- 라벨 원본(~/Downloads/008)은 삭제됨. 재빌드 필요 시 aihubshell 아닌 **curl 직접 다운로드**(macOS 한글 병합 버그) — `.env` `AIHUB_APIKEY`, filekey 466502~466513.


## bottom 트랙 완료 (2026-07-06)

- ✅ 기장별 83장 생성(팬츠·스커트 × 12색 × 숏/미디/롱) — 불량 3장 seed-offset 1 로 재생성
  (skirt_purple_long 앞뒤중복 · pants_purple_mid 두색 · skirt_black_long 치우침 → 전부 교정)
- ✅ R2: 구버전 orphan 24개 삭제 + 신버전 83 WebP 업로드(총 1.1MB), `tpo-clothing/items/*.webp`
- ✅ apply_item_images: 하의 12,350행 image_url = 기장 포함 키(bottom_pants_black_long.webp)
- ✅ recommend_bottoms 검증: 색+종류+기장 이미지 렌더 + AI 고지
- ⚠️ **여전히 남은 1건**: tpo-clothing 실제 공개 URL(placeholder pub-TPO-CLOTHING.r2.dev 로 검증).
  Cloudflare 에서 확인 후 진짜 서빙 DB 에 `apply_item_images --url-base <실제URL>` 재적용.
- 로컬 마스터 PNG: ~/DressUp-items/imgs/items/ (83장). 다른 카테고리(top/outer/dress)는 미생성.
