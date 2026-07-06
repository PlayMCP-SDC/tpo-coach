"""매니페스트 기반 상의·아우터 이미지 배치 생성 — 런팟(CUDA)용.

mflux(MLX, Apple Silicon 전용) 대신 diffusers 로 같은 모델
(Tongyi-MAI/Z-Image-Turbo)을 CUDA 에서 돌린다. 리포 임포트가 없어
이 파일 + 매니페스트 CSV 만 런팟에 올리면 동작한다.

런팟에서:
    pip install torch pillow "git+https://github.com/huggingface/diffusers"
    python run_items_gen_cuda.py --manifest manifest_top.csv --outdir out --limit 10
    python run_items_gen_cuda.py --manifest manifest_top.csv --outdir out

재개 안전(있는 파일 스킵). 한 장 실패는 failures.log 에 기록하고 계속.
불량 재생성은 파일 삭제 후 --seed-offset 1(2,3…) 로 다른 이미지를 얻는다.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time

MODEL = "Tongyi-MAI/Z-Image-Turbo"


def _load_manifest(path: str) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _pending(rows: list[dict], outdir: str) -> list[dict]:
    return [r for r in rows
            if not os.path.exists(os.path.join(outdir, r["filename"]))]


def _png_metadata(row: dict, steps: int, seed: int):
    """생성 이미지에 출처·프롬프트를 tEXt 청크로 심는다(AI 생성 고지)."""
    from PIL import PngImagePlugin

    meta = PngImagePlugin.PngInfo()
    meta.add_text("prompt", row["prompt"])
    meta.add_text("seed", str(seed))
    meta.add_text("steps", str(steps))
    meta.add_text("model", MODEL)
    meta.add_text("credit", "AI Generated Content")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description="상의·아우터 배치 생성(CUDA)")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=768)  # 제품샷 정사각
    ap.add_argument("--steps", type=int, default=9)
    ap.add_argument("--seed-offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="이번 실행 최대 장수(0=전부)")
    ap.add_argument("--dry-run", action="store_true", help="모델 없이 대상만 출력")
    args = ap.parse_args()

    rows = _load_manifest(args.manifest)
    os.makedirs(args.outdir, exist_ok=True)
    todo = _pending(rows, args.outdir)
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

    pipe = ZImagePipeline.from_pretrained(MODEL, torch_dtype=torch.bfloat16)
    pipe.to("cuda")

    fail_log = os.path.join(args.outdir, "failures.log")
    t0 = time.time()
    done = 0
    for r in todo:
        out = os.path.join(args.outdir, r["filename"])
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        seed = int(r["seed"]) + args.seed_offset
        try:
            image = pipe(
                prompt=r["prompt"],
                width=args.width,
                height=args.height,
                num_inference_steps=args.steps,
                guidance_scale=0.0,  # 터보: CFG 비활성(negative prompt 무효)
                generator=torch.Generator("cuda").manual_seed(seed),
            ).images[0]
            image.save(out, pnginfo=_png_metadata(r, args.steps, seed))
            done += 1
            elapsed = time.time() - t0
            eta = elapsed / done * (len(todo) - done) / 3600
            print(f"[{done}/{len(todo)}] {r['filename']} "
                  f"({elapsed / done:.1f}s/장, 남은 {eta:.1f}h)", flush=True)
        except KeyboardInterrupt:
            print("중단됨 — 재실행하면 이어서 생성.", flush=True)
            sys.exit(1)
        except Exception as e:  # noqa: BLE001 — 한 장 실패로 배치를 죽이지 않는다
            with open(fail_log, "a", encoding="utf-8") as lf:
                lf.write(f"{r['filename']}\t{type(e).__name__}: {e}\n")
            print(f"실패 {r['filename']}: {e}", flush=True)
    print(f"완료 {done}장, {(time.time() - t0) / 3600:.1f}h", flush=True)


if __name__ == "__main__":
    main()
