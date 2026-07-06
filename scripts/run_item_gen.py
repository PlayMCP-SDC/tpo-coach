"""매니페스트 기반 제품샷 배치 생성 — 재개 안전(있는 파일 스킵).

mflux 의 Z-Image-Turbo 를 1회 로드해 매니페스트의 프롬프트를 순회 생성한다.
mflux 설치 파이썬으로 실행:

  caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
      scripts/run_item_gen.py --manifest .../items_manifest.csv --outdir .../Ai-item

--seed-offset 로 불량 재생성 시 다른 이미지를 얻는다(동일 시드 재생성 회피).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time

NEGATIVE = (
    "person, human, model, face, hands, mannequin head, text, watermark, "
    "logo, multiple items, collage, split image, photo frame, film border"
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=768)  # 제품샷 정사각
    ap.add_argument("--steps", type=int, default=9)
    ap.add_argument("--seed-offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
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

    from mflux.models.common.config import ModelConfig
    from mflux.models.z_image.variants.z_image import ZImage

    model = ZImage(model_config=ModelConfig.z_image_turbo())
    fail_log = os.path.join(args.outdir, "failures.log")
    t0 = time.time()
    done = 0
    for r in todo:
        out = os.path.join(args.outdir, r["filename"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        try:
            image = model.generate_image(
                seed=int(r["seed"]) + args.seed_offset,
                prompt=r["prompt"],
                width=args.width,
                height=args.height,
                num_inference_steps=args.steps,
                negative_prompt=NEGATIVE,
            )
            image.save(path=out, export_json_metadata=False)
            done += 1
            elapsed = time.time() - t0
            eta = elapsed / done * (len(todo) - done) / 3600
            print(f"[{done}/{len(todo)}] {r['filename']} "
                  f"({elapsed / done:.0f}s/장, 남은 {eta:.1f}h)", flush=True)
        except KeyboardInterrupt:
            print("중단됨 — 재실행하면 이어서 생성.", flush=True)
            sys.exit(1)
        except Exception as e:  # noqa: BLE001
            with open(fail_log, "a", encoding="utf-8") as lf:
                lf.write(f"{r['filename']}\t{type(e).__name__}: {e}\n")
            print(f"실패 {r['filename']}: {e}", flush=True)
    print(f"완료 {done}장, {(time.time() - t0) / 3600:.1f}h", flush=True)


if __name__ == "__main__":
    main()
