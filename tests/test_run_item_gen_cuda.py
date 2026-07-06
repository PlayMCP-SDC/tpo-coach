"""제품샷 CUDA 배치 러너 — dry-run(모델 미로드) 검증."""

import csv
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_item_gen_cuda.py"


def _manifest(tmp_path):
    p = tmp_path / "m.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "subcategory", "color", "length",
                    "seed", "filename", "prompt"])
        w.writerow(["top", "blouse", "검정", "롱", "123",
                    "items/top_blouse_black_long.png",
                    "product photograph of a single long black blouse"])
    return p


def test_dry_run_lists_without_loading_model(tmp_path) -> None:
    out = tmp_path / "imgs"
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--manifest", str(_manifest(tmp_path)),
         "--outdir", str(out), "--dry-run"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert "top_blouse_black_long" in (r.stdout + r.stderr)
    # dry-run 은 torch/diffusers import 도, 파일 생성도 하지 않는다
    assert not (out / "items" / "top_blouse_black_long.png").exists()
