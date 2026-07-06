"""제품샷 배치 러너 — dry-run(모델 미로드) 검증."""

import csv
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_item_gen.py"


def _manifest(tmp_path):
    p = tmp_path / "m.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "subcategory", "color", "seed", "filename", "prompt"])
        w.writerow(["bottom", "pants", "검정", "123", "items/bottom_pants_black.png",
                    "product photograph of a single black trousers"])
    return p


def test_dry_run_lists_without_generating(tmp_path) -> None:
    out = tmp_path / "imgs"
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--manifest", str(_manifest(tmp_path)),
         "--outdir", str(out), "--dry-run"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0
    assert "bottom_pants_black" in (r.stdout + r.stderr)
    # dry-run 은 파일을 만들지 않는다
    assert not (out / "items" / "bottom_pants_black.png").exists()
