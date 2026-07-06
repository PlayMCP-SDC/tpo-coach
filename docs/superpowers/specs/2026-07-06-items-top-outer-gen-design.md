# 상의·아우터 단품 이미지 생성 파이프라인 설계

> 2026-07-06. 기존 `items/` 하의 단품 이미지(83장, mflux Z-Image-Turbo)에 이어
> top·outer 단품 이미지를 생성한다. 실행 환경은 **런팟(CUDA)** — mflux(MLX,
> Apple Silicon 전용)를 못 쓰므로 같은 모델을 **diffusers `ZImagePipeline`** 로 돌린다.

## 목표

- 셋업 DB(`outfits`)의 `top_*`/`outer_*` 라벨과 기계적으로 매칭되는
  단품 카탈로그 이미지 세트를 만든다 (AI-Hub 원본은 라이선스상 노출 불가 → AI 생성 대체).
- 하의와 동일 화풍(고스트 마네킹, 흰 배경, 768×768) 유지.
- 범위: **top + outer** (dress·하의 4색 보충은 후속, 매니페스트만 추가하면 되는 구조로).

## 산출물과 파일명 규칙

평면 구조로 기존 `DressUp/items/` 에 추가: `{part}_{category}_{color}_{variant}.png` (768×768)

### top — 소매 축, 10조합 × 16색 = 160장

| outfits.top_category | 토큰 | 변형 | 프롬프트 영문구 (구분 특징 포함) |
| --- | --- | --- | --- |
| 티셔츠 | `tshirt` | `long` `short` | cotton t-shirt with crew neck |
| 셔츠 | `shirt` | `long` `short` | button-up shirt with collar and button placket |
| 블라우스 | `blouse` | `long` `short` | women's chiffon blouse with delicate draped fabric |
| 니트웨어 | `knit` | `long` | knitted sweater with visible knit texture |
| 후드티 | `hoodie` | `long` | hooded sweatshirt with hood and kangaroo pocket |
| 탑 | `top` | `sleeveless` | women's sleeveless top |
| 브라탑 | `bratop` | `sleeveless` | cropped athletic bra top |

변형 수식어: `long`→long-sleeve, `short`→short-sleeve, `sleeveless`→sleeveless.

### outer — 길이 축, 10조합 × 16색 = 160장

| outfits.outer_category | 토큰 | 변형 | 프롬프트 영문구 |
| --- | --- | --- | --- |
| 코트 | `coat` | `normal` `long` | tailored overcoat |
| 가디건 | `cardigan` | `normal` `long` | knitted cardigan with button front |
| 패딩 | `padding` | `normal` `long` | padded puffer jacket |
| 재킷 | `jacket` | `normal` | tailored jacket |
| 점퍼 | `jumper` | `normal` | casual blouson jumper jacket |
| 짚업 | `zipup` | `normal` | zip-up track jacket |
| 베스트 | `vest` | `normal` | sleeveless vest |

변형 수식어: `normal`→hip-length, `long`→long full-length.

### 색상 — 16색 전부 (셋업 DB `*_color` 도메인 그대로)

기존 하의 12색 토큰(beige black blue brown green grey orange pink purple red
white yellow) + `navy` `skyblue` `teal` `khaki`.
프롬프트 색 표현: 검정 black · 흰색 white · 회색 grey · 남색 navy · 파랑 blue ·
하늘색 sky blue · 청록 teal · 초록 green · 카키 khaki · 노랑 yellow · 주황 orange ·
빨강 red · 분홍 pink · 보라 purple · 갈색 brown · 베이지 beige.

총 **320장**.

### DB 세분값 → 이미지 변형 접기 매핑 (매칭 단에서 사용, 빌더에 상수로 문서화)

- `top_sleeve`: 긴팔·7부소매→`long` / 반팔·캡→`short` / 민소매→`sleeveless` /
  없음·NULL→카테고리 기본(티셔츠 `short`, 셔츠·블라우스·니트웨어·후드티 `long`,
  탑·브라탑 `sleeveless`)
- `outer_length`: 크롭·노멀·하프→`normal` / 롱·맥시→`long` /
  NULL→카테고리 기본(코트 `long`, 그 외 `normal`)

## 컴포넌트 (스크립트 2개, 역할 분리)

### `scripts/build_items_manifest.py` — 로컬 실행, 리포 커밋

- 위 조합 테이블(상수) → `manifest_items_top_outer.csv` 전개.
  출력 기본 경로는 `--out` 인자로 받되 기본값 `../items/manifest_items_top_outer.csv`
  (리포 밖 `DressUp/items/`).
- 컬럼: `filename,part,category,color,variant,seed,prompt`.
- seed는 파일명 CRC32 등 **결정적 생성** — 재실행해도 같은 CSV.
- **파일럿 행을 CSV 맨 앞에 배치**: 티셔츠·셔츠·블라우스 × 흰색·빨강 × long(6장)
  + 니트웨어·후드티 흰색 long(2장) + 코트·패딩 검정 normal(2장) = 10장.
  본 배치 전 `--limit 10` 으로 생성해 카테고리 구분이 눈으로 되는지 확인,
  안 되면 영문구 조정 후 전체 재생성.
- 생성된 CSV를 눈으로 검토하는 것이 이 스크립트의 존재 이유.

### `scripts/run_items_gen.py` — 런팟 실행, 단독 파일

- 의존성: `torch`, `diffusers`(git 소스 설치 필요), `Pillow`. **리포 임포트 없음**
  — CSV와 이 파일만 업로드하면 동작.
- `ZImagePipeline.from_pretrained("Tongyi-MAI/Z-Image-Turbo",
  torch_dtype=bfloat16)` 1회 로드 → CSV 순회.
  기본값: 768×768, `num_inference_steps=9`, `guidance_scale=0.0`(터보 필수),
  행별 `torch.Generator("cuda").manual_seed(seed)`. VRAM 16GB면 충분.
- **이미 있는 파일은 스킵**(재개 안전), 한 장 실패는 `failures.log` 기록 후 계속
  — `run_gen_batch.py` 골격 재사용.
- 장당 프롬프트·seed·모델명·"AI Generated Content" 를 PNG 텍스트 청크로 임베드
  (하의 mflux 메타데이터에 준하는 출처 표기).
- CLI: `--manifest --outdir --width --height --steps --limit --verify`.
  `--verify` 는 생성 없이 CSV 대비 누락 파일 목록만 출력.
- 진행 로그: `[n/전체] 파일명 (초/장, 남은 예상)`.
- guidance 0.0이라 negative prompt는 효과 없음 — 하의도 사실상 같은 조건으로
  생성됐으므로 화풍 차이 없음(러너에 negative prompt 인자 자체를 두지 않는다).

## 실행 절차 (러너 docstring에 명시)

```bash
pip install torch pillow "git+https://github.com/huggingface/diffusers"
python run_items_gen.py --manifest manifest_items_top_outer.csv --outdir out --limit 10   # 파일럿
# 파일럿 눈검수 통과 후
python run_items_gen.py --manifest manifest_items_top_outer.csv --outdir out
python run_items_gen.py --manifest manifest_items_top_outer.csv --outdir out --verify
```

산출 폴더를 zip으로 받아 `DressUp/items/` 에 병합.

## 테스트

- 빌더 pytest: 총 320행 · 파일명 중복 없음 · 16색 × (top 10 + outer 10) 조합 커버 ·
  파일럿 10행이 맨 앞 · seed 결정성.
- 러너는 GPU 필요라 로컬 단위테스트 제외 — 런팟에서 `--limit 2` 스모크로 대체.
  단, CSV 파싱·스킵 로직은 순수 함수로 분리해 pytest 가능하면 포함.

## 결정 기록

- 실행 환경 = 런팟(CUDA) → mflux 불가, diffusers `ZImagePipeline` 사용 (모델 동일).
- 색상 16색 전부 (하의 12색은 후속으로 navy·skyblue·teal·khaki 4색 보충하면 일관).
- '탑' 파일명 `top_top_*` 은 어색하지만 기계적 매핑을 위해 유지.
- outer 변형 토큰은 `normal`/`long` (하의의 `mid` 와 다른 축이므로 다른 이름이 맞다).
- 매니페스트 CSV·이미지 모두 기존 `DressUp/items/` 에 저장 (리포 밖, zip 배포).
- 카테고리 구분(특히 셔츠 vs 블라우스)은 프롬프트 영문구의 시각 특징으로 강제하고,
  파일럿 10장으로 배치 전 검증한다.
