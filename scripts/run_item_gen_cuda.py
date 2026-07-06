"""매니페스트 기반 제품샷 배치 생성 — CUDA/diffusers 버전 (RunPod 용).

run_item_gen.py(맥 mflux/MLX)의 CUDA 포팅. 같은 매니페스트 CSV
(category,subcategory,color,length,seed,filename,prompt)를 읽어 Z-Image-Turbo 를
diffusers 로 배치 생성한다. 재개 안전(있는 파일 스킵), --seed-offset 로 불량 교정.

RunPod PyTorch pod 에서:
  pip install "diffusers>=0.37.1" "transformers>=4.51" accelerate safetensors
  python run_item_gen_cuda.py --manifest manifest_top.csv --outdir out

조사 확정 사항(출처: HF Tongyi-MAI/Z-Image-Turbo, diffusers docs):
- ZImagePipeline 네이티브(trust_remote_code·HF 토큰 불필요, Apache-2.0, gated 아님)
- **bfloat16 필수** — fp16 은 검은/NaN 이미지
- **guidance_scale=0.0 필수** — Turbo 는 CFG distill(기본 5.0 이면 망함)
- negative_prompt 는 guidance_scale<1 에서 무시됨(무해하나 무효). mflux NEGATIVE 참고:
  "person, human, model, face, hands, ..., film border"
- num_images_per_prompt>1 은 diffusers 버그 → 한 장씩 루프(이 스크립트가 그렇게 함)
- 모델 디스크 ~33GB. HF_HOME 을 network volume 로 두면 재다운로드 회피.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=768)  # 제품샷 정사각
    ap.add_argument("--steps", type=int, default=9)
    ap.add_argument("--seed-offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--model", default="Tongyi-MAI/Z-Image-Turbo")
    ap.add_argument("--dry-run", action="store_true", help="모델 없이 대상만 출력")
    args = ap.parse_args()

    with open(args.manifest, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    os.makedirs(args.outdir, exist_ok=True)
    todo = [
        r for r in rows
        if not os.path.exists(os.path.join(args.outdir, r["filename"]))
    ]
    if args.limit:
        todo = todo[: args.limit]
    print(f"전체 {len(rows)}행 / 남은 {len(todo)}행", flush=True)

    if args.dry_run:
        for r in todo:
            print(f"[dry-run] {r['filename']}", flush=True)
        return
    if not todo:
        return

    import torch
    from diffusers import ZImagePipeline

    print("모델 로드 중 (첫 실행이면 ~33GB 다운로드)...", flush=True)
    t0 = time.time()
    pipe = ZImagePipeline.from_pretrained(
        args.model,
        torch_dtype=torch.bfloat16,  # 필수 — fp16 은 검은 이미지
        low_cpu_mem_usage=False,
    )
    pipe.to("cuda")
    print(f"모델 로드 완료 ({time.time() - t0:.0f}s)", flush=True)

    fail_log = os.path.join(args.outdir, "failures.log")
    t0 = time.time()
    done = 0
    for r in todo:
        out = os.path.join(args.outdir, r["filename"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            gen = torch.Generator("cuda").manual_seed(
                int(r["seed"]) + args.seed_offset
            )
            image = pipe(
                prompt=r["prompt"],
                width=args.width,
                height=args.height,
                num_inference_steps=args.steps,
                guidance_scale=0.0,  # 필수 — Turbo CFG distill
                generator=gen,
            ).images[0]
            image.save(out)
            done += 1
            elapsed = time.time() - t0
            eta = elapsed / done * (len(todo) - done) / 3600
            print(f"[{done}/{len(todo)}] {r['filename']} "
                  f"({elapsed / done:.1f}s/장, 남은 {eta:.2f}h)", flush=True)
        except KeyboardInterrupt:
            print("중단됨 — 재실행하면 이어서 생성.", flush=True)
            sys.exit(1)
        except Exception as e:  # noqa: BLE001 — 한 장 실패로 배치 안 죽임
            with open(fail_log, "a", encoding="utf-8") as lf:
                lf.write(f"{r['filename']}\t{type(e).__name__}: {e}\n")
            print(f"실패 {r['filename']}: {e}", flush=True)
    print(f"완료 {done}장, {(time.time() - t0) / 3600:.2f}h", flush=True)


if __name__ == "__main__":
    main()
