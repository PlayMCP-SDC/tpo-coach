# 상의·아우터 단품 이미지 생성 설계

> 2026-07-06. 기존 `items/` 하의 단품 이미지(83장)에 이어 상의·아우터 단품
> 이미지를 생성한다. **완전 독립 카탈로그** — 이미지 파일 자체가 데이터 원천이고,
> `clothing.db`(71501/outfits)는 쓰지 않는다.

## 원칙 — 파일명이 데이터의 단일 출처

- 우리가 쓰는 데이터는 딱 두 가지: `items/` 의 **하의 이미지(기존 83장)** 와
  **이번에 생성할 상의·아우터 이미지**. 71501 도 outfits 도 안 쓴다.
- 파일명 규약이 곧 스키마다: `{part}_{type}_{color_slug}[_{variant}].png`
  (예: `top_tshirt_black_long.png`, `outer_coat_navy_long.png`).
  추후 DB 는 이 폴더를 스캔해 파일명을 파싱하면 된다(**하의 DB 1개 · 상의 DB 1개**,
  아우터는 상의 DB 에 포함 — 이번 PR 범위 밖, 이미지 생성이 선행).

## 조합 — 상의 7종(소매축) + 아우터 7종(길이축) × 16색 = 320장

### 상의 (소매 축)

| type 슬러그 | 변형 | 프롬프트 의류구(구분 특징) |
| --- | --- | --- |
| tshirt | long, short | cotton t-shirt with crew neck |
| shirt | long, short | button-up shirt with collar and button placket |
| blouse | long, short | women's chiffon blouse with delicate draped fabric |
| knit | long | knitted sweater with visible knit texture |
| hoodie | long | hooded sweatshirt with hood and kangaroo pocket |
| top | sleeveless | women's sleeveless top |
| bratop | sleeveless | cropped athletic bra top |

변형 수식어: long→long-sleeve, short→short-sleeve, sleeveless→(생략, 의류구가 내포).

### 아우터 (길이 축)

| type 슬러그 | 변형 | 프롬프트 의류구 |
| --- | --- | --- |
| coat | normal, long | tailored overcoat |
| cardigan | normal, long | knitted cardigan with button front |
| padding | normal, long | padded puffer jacket |
| jacket | normal | tailored jacket |
| jumper | normal | casual blouson jumper jacket |
| zipup | normal | zip-up track jacket |
| vest | normal | sleeveless vest |

변형 수식어: normal→hip-length, long→long full-length.

### 색상 — 16색

검정·흰색·회색·남색·파랑·하늘색·청록·초록·카키·노랑·주황·빨강·분홍·보라·갈색·베이지.
파일명 슬러그는 ASCII(하늘색→skyblue). CSV 에 한글 색도 보존(추후 색 매칭용).

### 프롬프트 템플릿 (하의와 동일 화풍)

```
product photograph of a single {변형수식어} {영어색} {의류구}, isolated on a
plain white background, ghost mannequin invisible mannequin effect, centered,
front view, no person, no model, no face, studio lighting, photorealistic,
high detail fabric texture, e-commerce catalog style
```

## 컴포넌트 (2개 스크립트)

### `scripts/build_items_manifest.py` — 로컬, 생성 전 검토용
- DB 없이 조합표 상수만으로 320행 CSV 전개.
  컬럼: `filename, part, type, color(한글), variant, seed, prompt`.
- 시드는 파일명 sha256 앞 8자리 → 재실행해도 같은 CSV(재현성).
- `--part top|outer|all`(기본 all). `--out` 필수.

### `scripts/run_items_gen_cuda.py` — 런팟(CUDA), 단독 파일
- mflux(MLX, Apple Silicon 전용) 대신 **diffusers `ZImagePipeline`** 로 같은 모델
  (Tongyi-MAI/Z-Image-Turbo)을 CUDA 에서. 리포 임포트 없음 → 이 파일 + CSV 만 업로드.
- bf16, `num_inference_steps=9`, `guidance_scale=0.0`(터보 필수),
  행별 `manual_seed(seed + seed_offset)`. VRAM 16GB면 충분.
- 재개 안전(있는 파일 스킵), 한 장 실패는 `failures.log` 기록 후 계속,
  `--dry-run`(모델 없이 대상만), `--limit`, `--seed-offset`(불량 재생성).
- 생성 PNG 에 프롬프트·`credit=AI Generated Content` 를 tEXt 로 임베드.

## 검증 (완료)

- 매니페스트: 320행(상의 160/아우터 160)·16색·파일명 중복 0·프롬프트 구분 특징 확인.
- 러너 dry-run: GPU 없이 대상 목록 출력, 파일 미생성, 재개-스킵(320→319) 확인.
- **파일럿 10장 로컬 생성(mflux)**: 티셔츠·셔츠·블라우스·니트·후드·탑·브라탑 전부
  눈으로 명확히 구분, 색상 정확, 하의와 화풍 일관 → 프롬프트 조정 불필요.
  ※ 런팟은 diffusers/CUDA 라 같은 시드라도 픽셀은 다르나 화풍·품질 동일.

## 실행 절차 (팀원용 — 런팟)

```bash
# 로컬: 매니페스트 생성 (상의만 먼저면 --part top)
python scripts/build_items_manifest.py --out manifest_items.csv

# 런팟: run_items_gen_cuda.py + manifest_items.csv 업로드 후
pip install torch pillow "git+https://github.com/huggingface/diffusers"
python run_items_gen_cuda.py --manifest manifest_items.csv --outdir out --limit 10  # 파일럿
python run_items_gen_cuda.py --manifest manifest_items.csv --outdir out             # 전체
```

산출 `out/*.png` 를 받아 `DressUp/items/` 에 병합. 불량은 파일 삭제 후 `--seed-offset 1`.

## 범위 밖 (후속)

- 파일명 파싱 → 하의 DB·상의 DB 빌더 + 단품 추천 도구 연결. 이미지가 나온 뒤 진행.
- 하의 4색(남색·하늘색·청록·카키) 보충 여부는 그때 결정.
