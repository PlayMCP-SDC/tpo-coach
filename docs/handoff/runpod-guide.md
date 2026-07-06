# RunPod 에서 단품 제품샷 배치 생성 (CUDA / Z-Image-Turbo)

> 맥(mflux)이 ~600초/장이라 느려서, 상의·아우터 320장은 CUDA GPU(RunPod)로 돌린다.
> 스크립트: **`scripts/run_items_gen_cuda.py`** (main, 팀원 작성 — 방식 통일로 단일화).
> 매니페스트는 `scripts/build_items_manifest.py` 로 로컬에서 먼저 만든다.
> 설계·조합표: `docs/superpowers/specs/2026-07-06-items-top-outer-gen-design.md`

## 0. 준비 — 매니페스트 (로컬, 생성 전 검토)

```bash
python scripts/build_items_manifest.py --out manifest_items.csv              # 전체 320
python scripts/build_items_manifest.py --out manifest_top.csv --part top     # 상의만 160
```

DB 불필요(조합표 상수 전개). 시드가 파일명 해시라 재실행해도 같은 CSV.

## 1. Pod 띄우기

- RunPod 콘솔 → **GPU Pod** → 템플릿 **RunPod PyTorch 2.x** (CUDA 12.x).
- VRAM 16GB면 충분(A5000/A40 등). 실측 A5000 ~5초/장 → **320장 ≈ 30분**.
- **Network Volume**을 `/workspace`에 마운트 → 모델 ~33GB를 한 번만 받아 재사용.
  jamin pod `promising_maroon_leopard` 볼륨엔 이미 캐시돼 있음(재시작만 하면 됨).
- 접속: 콘솔의 **Jupyter Lab** 또는 **Web Terminal / SSH**.

## 2. 환경 설치 (pod 터미널)

```bash
export HF_HOME=/workspace/hf-cache          # 모델 캐시를 볼륨에 (재다운로드 방지)
# ⚠️ torch 업그레이드 필수 — 템플릿의 torch 2.4.1 은 diffusers 0.37 과 비호환 (아래 함정표)
pip install -U "torch==2.6.0" --index-url https://download.pytorch.org/whl/cu124
pip uninstall -y torchvision torchaudio    # 2.4.1용 빌드 잔재 제거(우리 파이프라인엔 불필요)
pip install "diffusers==0.37.1" "transformers>=4.51" accelerate safetensors pillow
```

> 2026-07-06 실측 검증 조합: **torch 2.6.0+cu124 + diffusers 0.37.1** (A5000, ~5.4초/장).
> pip 설치는 컨테이너 디스크라 **pod 를 껐다 켜면 매번 다시** 해야 한다(모델 캐시는 볼륨이라 유지).

## 3. 스크립트 + 매니페스트 올리기

러너는 리포 임포트가 없어 **파일 2개만 올리면 동작**:

```bash
# 방법 A: git clone (간단)
cd /workspace && git clone <이 레포 URL> tpo-coach && cd tpo-coach
# 방법 B: runpodctl send run_items_gen_cuda.py / manifest_items.csv, 또는 Jupyter 업로드
```

## 4. ⚠️ 파일럿 먼저 (10장) — 품질 확인 필수

**바로 전체 돌리지 말 것.** Turbo 는 `negative_prompt` 무효(guidance_scale=0)라
mflux 파일럿과 픽셀이 다를 수 있다(화풍·품질은 동일 확인됨).

```bash
python scripts/run_items_gen_cuda.py \
  --manifest manifest_items.csv --outdir /workspace/out --limit 10
```

- 첫 실행은 모델 ~33GB 다운로드 포함(볼륨 캐시 있으면 스킵).
- 10장을 Jupyter 로 열어 확인 — 색·종류 구분(셔츠/블라우스 등)·흰 배경·사람 없음.
- 불량은 해당 파일 삭제 후 `--seed-offset 1`(2, 3…)로 재생성.
- `--dry-run` 으로 모델 없이 대상 목록만 점검 가능.

## 5. 전체 배치 (파일럿 OK 후)

```bash
# 세션 끊겨도 계속 돌게 nohup/tmux. 있는 파일은 스킵(재개 안전).
nohup python scripts/run_items_gen_cuda.py \
  --manifest manifest_items.csv --outdir /workspace/out > gen.log 2>&1 &
tail -f gen.log
```

`failures.log`(outdir)에 실패 건이 남는다 — 끝나고 확인.

## 6. 결과 회수 → 맥에서 뒷단 처리

```bash
# pod: tar 후 전송 (runpodctl send / Jupyter 다운로드 / R2 sync)
cd /workspace/out && tar czf items.tgz *.png
runpodctl send items.tgz          # 맥에서 runpodctl receive <code>

# 맥: 로컬 마스터(~/DressUp-items/imgs/items/)에 병합 → R2 업로드(PNG→WebP)
uv run --extra upload python scripts/upload_item_images.py --images-dir <풀린 폴더>
```

- ⚠️ 서빙 URL 반영은 스캔-DB 빌더(후속 작업) 몫 — `RESUME-HERE.md` 의 "다음 할 일" 참고.
  tpo-clothing 버킷 공개 URL 도 아직 미확정.
- 다 끝나면 **pod terminate**(요금 절약). 모델은 network volume 에 남는다.

## 7. 함정 체크리스트 (러너에 이미 반영됨, 참고용)

| 함정 | 처리 |
| --- | --- |
| **템플릿 torch 2.4.1 + diffusers 0.37 비호환** | ① import 시 `infer_schema(func): Parameter q has unsupported type` (diffusers 가 flash-attn-3 커스텀 op 를 무조건 등록하는데 2.4 의 infer_schema 가 문자열 어노테이션을 못 읽음 — flash-attn 삭제로는 안 풀림) ② 생성 시 `scaled_dot_product_attention() got an unexpected keyword argument 'enable_gqa'` (torch 2.5 에서 추가된 인자). **해법: `pip install -U "torch==2.6.0" --index-url https://download.pytorch.org/whl/cu124`** |
| fp16 = 검은/NaN 이미지 | `torch.bfloat16` 고정 (러너에 하드코딩) |
| guidance_scale 기본 5.0 | `guidance_scale=0.0` 명시 (Turbo CFG distill 필수) |
| num_images_per_prompt>1 diffusers 버그 | 한 장씩 루프 (러너 구조) |
| negative_prompt 무효 | guidance_scale=0 이라 무시됨 → 파일럿으로 품질 확인 |
| 모델 재다운로드 | `HF_HOME=/workspace/hf-cache` (network volume) |
| HF 토큰 | 불필요 (Z-Image-Turbo 는 gated 아님, Apache-2.0) |

## 참고

- 생성 PNG 에는 러너가 프롬프트·시드·`credit=AI Generated Content` 를 tEXt 메타데이터로 심는다.
- 하의(bottom) 83장은 맥 mflux 로 이미 완료 — 이 가이드는 **상의·아우터**용.
