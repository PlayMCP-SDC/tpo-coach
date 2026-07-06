# 개별 의류 이미지 생성 기준 (인수인계 — 상의/아우터/원피스용)

> 하의(bottom) 이미지를 만들 때 쓴 **기준·코드·명령**. 팀원이 상의(top) 등을
> 같은 방식으로 만들 수 있게 정리. 파이프라인은 카테고리 무관하게 동일하다.

## 0. 핵심 — 코드는 그대로, `--category`만 바꾸면 됨

같은 스크립트로 상의/아우터/원피스 다 만든다. 새 코드 필요 없음.

## 1. 이미지 정체성 (몇 장을 만드나)

**distinct (category, subcategory, color, length) 당 1장.** 옷 5만 개를 개별
생성하는 게 아니라, "검정 blouse 롱" 같은 조합당 1장 → 같은 조합의 모든 옷이
그 대표 이미지를 공유한다. 그래서 수백 장이면 끝.

- 상의(top): **171장** · 아우터: **48장** · 원피스: **22장**
- length: 상의는 top_length_type(crop/normal/long → 숏/미디/롱). **아우터·원피스는
  기장 라벨이 없어 NULL** → 접미사 없이 (category, subcategory, color) 로 접힘.

## 2. 기준 (build_item_manifest.py 에 다 있음)

- **프롬프트 템플릿**: `product photograph of a single {기장수식어} {영어색} {의류명사},
  isolated on a plain white background, ghost mannequin invisible mannequin effect,
  centered, front view, no person, no model, no face, studio lighting, photorealistic,
  high detail fabric texture, e-commerce catalog style`
- **색 매핑** `COLOR16_EN`: 16색 한글→영어 (검정→black …). 서빙 DB 매칭용 한글 16색은 그대로 보존.
- **의류 명사** `GARMENT_EN`: subcategory→영어 (blouse→blouse, sweater→knit sweater, coat→coat …).
- **기장 수식어** `_LEN_PHRASE`: 종류별 자연스러운 표현. 없으면 기본값(숏→cropped, 미디→'', 롱→long).
- **키 규약** `item_key()`: `{category}_{subcategory}_{color_en}[_short|_mid|_long]`.
  파일명·R2 키·URL·서빙 매칭의 **단일 출처**. 절대 문자열로 따로 조립하지 말 것.
- **시드**: `sha256(item_key)[:8]`. 불량 재생성은 `--seed-offset N`(같은 시드면 같은 불량 재현됨).

## 3. 실행 (상의 예시)

```bash
cd ~/projects/MCP/tpo-coach   # 이 브랜치 체크아웃

# ① 매니페스트 (clothing.db 필요 — 아래 4번 참고. 이미 만든 CSV 를 써도 됨)
uv run python -m playmcp_server.db.build_item_manifest \
    --db <clothing.db> --out ~/manifest_top.csv --category top

# ② 생성 (mflux 설치 파이썬). 재개 안전(있는 파일 스킵), --seed-offset 로 불량 교정
caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
    scripts/run_item_gen.py --manifest ~/manifest_top.csv --outdir ~/Ai-item

# ③ R2 업로드 (PNG→WebP 자동 변환, tpo-clothing/items/*.webp)
uv run --extra upload python scripts/upload_item_images.py --images-dir ~/Ai-item

# ④ 서빙 DB 반영 (clothing_items.image_url = 기장 포함 키)
uv run python -m playmcp_server.db.apply_item_images \
    --db <서빙 clothing.db> --images-dir ~/Ai-item --url-base <tpo-clothing 공개 URL>
```

## 4. 필요한 것 / 주의점

- **mflux + Z-Image-Turbo**: `~/.local/share/uv/tools/mflux/bin/python`. `uv tool install mflux`.
  모델 가중치는 첫 생성 시 자동 다운로드(HF, 토큰 불필요, ~20GB). ⚠️ 다운로드 중단되면
  `.incomplete` 남아 노이즈 이미지 나옴 → `snapshot_download` 로 완결 후 재생성.
- **clothing.db** (55,056 아이템 + length): 매니페스트 생성에 필요. jamin 이 보유
  (`~/DressUp-items/clothing.db`, 22MB) → 전달받거나, 아래 미리 만든 매니페스트 사용.
  **미리 만든 매니페스트**: `docs/handoff/manifest_top.csv`, `manifest_outer.csv`,
  `manifest_dress.csv` (이 커밋에 포함 — DB 없이 ② 부터 바로 시작 가능).
- **불량 이미지**: 앞/뒤 뷰나 고스트 마네킹 발 노출은 정상(제품샷 스타일). 두 색이 한 장에
  들어가거나·구도 치우침·기형만 교정 대상 → 파일 삭제 후 `--seed-offset 1`(안 되면 2,3…).
- **WebP**: 업로드 시 PNG→WebP 자동 변환(용량 ~97%↓). URL 확장자는 `.webp`, 로컬 마스터는 `.png`.
- **공개 URL**: `tpo-clothing` 버킷 Cloudflare 공개 URL(Public Development URL) 확인 필요.
  ④의 `--url-base` 에 그 값을 넣어야 실제로 이미지가 뜬다.

## 5. 하의(bottom) 결과 참고 (완료됨)

- 107장 생성(팬츠·스커트 × 16색 × 숏/미디/롱), R2 업로드·DB 반영·검증 완료.
  최초 12색 83장 → 상·하의 팔레트 통일 위해 4색(남색·하늘색·청록·카키) 24장 추가.
- `recommend_bottoms` 가 색+종류+기장 이미지 + "AI 생성 이미지" 고지 렌더 확인.
