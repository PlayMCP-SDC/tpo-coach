# RunPod 에서 제품샷 배치 생성 (CUDA / Z-Image-Turbo)

> 맥(mflux)이 ~600초/장이라 느려서, CUDA GPU(RunPod)로 상의/아우터/원피스(~241장)를
> 몇 분에 생성한다. 스크립트: `scripts/run_item_gen_cuda.py`. 뒷단(WebP 업로드·DB 반영)은
> 맥에서 기존 도구로 이어서 하면 된다.

## 0. 왜 CUDA / 무엇이 다른가

- `run_item_gen.py`(mflux/MLX)는 애플 전용 → RunPod(CUDA)에선 못 씀.
- `run_item_gen_cuda.py`가 **같은 매니페스트 CSV**를 읽어 diffusers `ZImagePipeline`으로 생성.
  재개 안전·`--seed-offset`·`failures.log` 동일. 결과 파일명·키 규약 동일(뒷단 그대로 호환).
- 확정 사실(조사): Z-Image-Turbo 는 diffusers 네이티브, **HF 토큰 불필요**, Apache-2.0,
  6B 파라미터·**16GB VRAM 충분**, 디스크 **~33GB**.

## 1. Pod 띄우기

- RunPod 콘솔 → **GPU Pod** → 템플릿 **RunPod PyTorch 2.x** (CUDA 12.x).
- GPU: **A40(48GB) 또는 A100** 권장(여유). VRAM만 보면 A5000(24GB)도 가능.
- **Network Volume**를 붙이고 `/workspace`에 마운트 → 모델 ~33GB를 한 번만 받아 재사용.
  (없으면 pod 재생성마다 재다운로드)
- 접속: 콘솔의 **Jupyter Lab** 또는 **Web Terminal / SSH**.

## 2. 환경 설치 (pod 터미널)

```bash
export HF_HOME=/workspace/hf-cache          # 모델 캐시를 볼륨에 (재다운로드 방지)
pip install "diffusers>=0.37.1" "transformers>=4.51" accelerate safetensors
# torch 는 PyTorch 템플릿에 이미 CUDA 빌드로 있음. 없으면:
#   pip install torch --index-url https://download.pytorch.org/whl/cu121
```

> diffusers 는 **>=0.37.1** 권장(0.37.0 의 guidance-threshold 버그 회피). 최신(0.38/0.39)도 OK.

## 3. 스크립트 + 매니페스트 올리기

레포에 이미 있으니 **git clone**이 제일 간단:
```bash
cd /workspace
git clone <이 레포 URL> tpo-coach && cd tpo-coach
git checkout feat/clothing-item-images   # 또는 머지됐으면 main
# 매니페스트: docs/handoff/manifest_top.csv (171) / manifest_outer.csv (48) / manifest_dress.csv (22)
```
(git 안 쓰면 `runpodctl send <파일>` / Jupyter 업로드로 스크립트·CSV만 올려도 됨)

## 4. ⚠️ 파일럿 먼저 (5장) — 품질 확인 필수

**바로 전체 돌리지 말 것.** CUDA/Turbo 는 `negative_prompt`가 무효(guidance_scale=0)라,
맥 mflux 결과와 품질이 미묘하게 다를 수 있다. 5장 뽑아 육안 확인:

```bash
cd /workspace/tpo-coach
python scripts/run_item_gen_cuda.py \
  --manifest docs/handoff/manifest_top.csv \
  --outdir /workspace/out --limit 5
```
- 첫 실행은 모델 ~33GB 다운로드(수 분) 포함. 이후는 캐시 재사용.
- `/workspace/out/items/*.png` 5장을 Jupyter 로 열어 확인 — 색·형태·흰 배경·사람없음 OK 인지.
- 이상하면 `--seed-offset 1` 로 재시도, 또는 프롬프트/스텝 조정(맥 결과와 비교).

## 5. 전체 배치 (파일럿 OK 후)

```bash
# 세션 끊겨도 계속 돌게 nohup/tmux. 재개 안전이라 끊겨도 이어짐.
nohup python scripts/run_item_gen_cuda.py \
  --manifest docs/handoff/manifest_top.csv --outdir /workspace/out > gen.log 2>&1 &
tail -f gen.log
# outer / dress 도 같은 --outdir 로 이어서:
python scripts/run_item_gen_cuda.py --manifest docs/handoff/manifest_outer.csv --outdir /workspace/out
python scripts/run_item_gen_cuda.py --manifest docs/handoff/manifest_dress.csv --outdir /workspace/out
```
- 예상: 장당 ~1~3초(RTX4090 실측 2.3초 기준) → **241장 ~10분**. A40/A100 실측은 파일럿에서 확인.

## 6. 결과 회수 → 맥에서 뒷단 처리

생성 이미지(`/workspace/out/items/*.png`)를 맥으로 가져와 **기존 도구**로 이어서:
```bash
# pod 에서 tar 후 전송 (runpodctl send, 또는 Jupyter 다운로드, 또는 R2 로 sync)
cd /workspace/out && tar czf items.tgz items/
runpodctl send items.tgz          # 맥에서 runpodctl receive <code>

# 맥에서: 압축 풀고 → WebP 업로드 → DB 반영 (하의 때와 동일)
uv run --extra upload python scripts/upload_item_images.py --images-dir <풀린 폴더>
uv run python -m playmcp_server.db.apply_item_images --db <서빙 db> --images-dir <풀린 폴더> --url-base <공개 URL>
```
- 다 끝나면 **pod terminate**(요금 절약). 모델은 network volume 에 남아 다음에 재사용.

## 7. 함정 체크리스트 (스크립트에 이미 반영됨, 참고용)

| 함정 | 처리 |
| --- | --- |
| fp16 = 검은 이미지 | `torch.bfloat16` 고정 (스크립트에 하드코딩) |
| guidance_scale 기본 5.0 | `guidance_scale=0.0` 명시 (Turbo 필수) |
| num_images_per_prompt>1 버그 | 한 장씩 루프 (스크립트 구조) |
| negative_prompt 무효 | guidance_scale=0 이라 무시됨 → 파일럿으로 품질 확인 |
| 모델 재다운로드 | `HF_HOME=/workspace/hf-cache` (network volume) |

## 참고
- 스크립트: `scripts/run_item_gen_cuda.py` (dry-run: `--dry-run`)
- 생성 기준·프롬프트 규칙: `docs/handoff/item-image-guide.md`
- 하의(bottom)는 맥에서 이미 완료(83장). 이 가이드는 **상의/아우터/원피스**용.
