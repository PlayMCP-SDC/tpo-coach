"""매니페스트 기반 이미지 배치 생성 — 재개 안전(이미 있는 파일 스킵).

mflux 의 Z-Image-Turbo 를 1회 로드해 매니페스트 CSV 의 프롬프트를 순회 생성한다.
mflux 가 설치된 파이썬으로 실행해야 한다:

  caffeinate -is ~/.local/share/uv/tools/mflux/bin/python \
      scripts/run_gen_batch.py --manifest .../manifest.csv --outdir .../images

중단 후 재실행하면 만들어진 파일은 건너뛴다. 실패 행은 failures.log 에 기록.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time

NEGATIVE = (
    "film border, photo frame, black frame edges, text, watermark, logo, "
    "split image, collage, multiple people, face close-up, deformed hands"
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=1152)
    ap.add_argument("--steps", type=int, default=9)
    ap.add_argument(
        "--limit", type=int, default=0, help="이번 실행에서 생성할 최대 장수(0=전부)"
    )
    args = ap.parse_args()

    with open(args.manifest, newline="") as f:
        rows = list(csv.DictReader(f))
    os.makedirs(args.outdir, exist_ok=True)
    todo = [
        r for r in rows
        if not os.path.exists(os.path.join(args.outdir, r["filename"]))
    ]
    if args.limit:
        todo = todo[: args.limit]
    print(f"전체 {len(rows)}행 / 남은 {len(todo)}행 생성 시작", flush=True)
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
                seed=int(r["seed"]),
                prompt=r["prompt"],
                width=args.width,
                height=args.height,
                num_inference_steps=args.steps,
                negative_prompt=NEGATIVE,
            )
            image.save(path=out, export_json_metadata=False)
            done += 1
            elapsed = time.time() - t0
            eta_h = elapsed / done * (len(todo) - done) / 3600
            print(
                f"[{done}/{len(todo)}] {r['id']} "
                f"{r['style']}/{r['season']}/{r['gender']}/{r['view']}"
                f" ({elapsed / done:.0f}s/장, 남은 예상 {eta_h:.1f}h)",
                flush=True,
            )
        except KeyboardInterrupt:
            print("중단됨 — 재실행하면 이어서 생성합니다.", flush=True)
            sys.exit(1)
        except Exception as e:  # noqa: BLE001 — 한 장 실패로 배치를 죽이지 않는다
            with open(fail_log, "a") as lf:
                lf.write(f"{r['id']}\t{type(e).__name__}: {e}\n")
            print(f"실패 {r['id']}: {e}", flush=True)
    print(f"완료: {done}장, 총 {(time.time() - t0) / 3600:.1f}h", flush=True)


if __name__ == "__main__":
    main()
