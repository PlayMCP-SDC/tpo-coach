"""clothing_items 이미지 → 복합 색상 비율(item_colors) 적재 (task 2).

각 라벨의 폴리곤으로 옷 영역만 크롭 → extract_colors → item_colors.
이미지는 **로컬 원천(zip 또는 폴더)** 에서 bytes 로 불러온다(외부 URL 아님, 오프라인).

참고(2026-07-02 결정): 71501은 착용컷(shot=wear)이 많아 픽셀 색추출이 살·조명에
오염된다(핑크→카키 등). 따라서 **DB 색 소스는 라벨색(label_color)을 채택**하고,
이 배치는 선택적이다 — (a) 런타임 extract_color 도구와 동일 로직 검증용,
(b) 정밀 색이 필요할 때 **플랫 상품컷(shot=front/back)에 한해** 색 비율 보강용.
착용컷 색추출은 신뢰도가 낮으니 그대로 쓰지 말 것.

CLI: python -m playmcp_server.db.build_item_colors <labeldir>... \
        --images <원천.zip|폴더>... [--dest data/clothing.db] [--limit N] [--top-k 5]
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import sqlite3
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

from PIL import Image, ImageDraw

from playmcp_server.db import schema
from playmcp_server.tools.color import extract_colors

logger = logging.getLogger("playmcp_server.db.build_item_colors")
_DATA = Path(__file__).resolve().parent.parent / "data"


class ImageSource:
    """파일명('<stem>.jpg') → bytes. zip 멤버와 폴더를 모두 지원한다."""

    def __init__(self, paths: list[Path]) -> None:
        self._members: dict[str, tuple[zipfile.ZipFile, str]] = {}
        self._dirs: list[Path] = []
        for p in paths:
            if p.suffix.lower() == ".zip":
                zf = zipfile.ZipFile(p)
                for n in zf.namelist():
                    if n.lower().endswith(".jpg"):
                        self._members.setdefault(Path(n).name, (zf, n))
            elif p.is_dir():
                self._dirs.append(p)

    def get(self, filename: str) -> bytes | None:
        m = self._members.get(filename)
        if m:
            zf, name = m
            return zf.read(name)
        for d in self._dirs:
            hit = next(iter(d.rglob(filename)), None)
            if hit:
                return hit.read_bytes()
        return None


def crop_polygon(data: bytes, points: list[float]) -> bytes:
    """폴리곤 밖을 흰색으로 마스킹 후 bbox 크롭 → JPEG bytes (배경 제거 효과)."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    xy = list(zip(points[0::2], points[1::2], strict=False))
    xs = [p[0] for p in xy]
    ys = [p[1] for p in xy]
    bbox = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(xy, fill=255)
    white = Image.new("RGB", img.size, (255, 255, 255))
    crop = Image.composite(img, white, mask).crop(bbox)
    out = io.BytesIO()
    crop.save(out, "JPEG", quality=90)
    return out.getvalue()


def _polygon(doc: dict) -> list[float] | None:
    for a in doc.get("annotation", []):
        if a.get("annotation_type") == "Polygon" and a.get("annotation_point"):
            return a["annotation_point"]
    return None


def iter_labels(dirs: list[Path]) -> Iterator[Path]:
    for d in dirs:
        yield from sorted(Path(d).rglob("*.json"))


_INSERT = "INSERT OR REPLACE INTO item_colors VALUES (?,?,?,?,?)"


def build(
    labeldirs: list[str], images: list[str], dest: Path,
    *, top_k: int = 5, limit: int = 0,
) -> tuple[int, int]:
    """라벨 폴리곤 + 로컬 이미지로 색 비율을 뽑아 item_colors 에 적재.

    Returns (done, missing). missing = 이미지/폴리곤이 없어 건너뛴 수.
    """
    src = ImageSource([Path(p) for p in images])
    conn = sqlite3.connect(dest)
    done = missing = 0
    buf: list[tuple] = []
    try:
        schema.init_schema(conn)  # 스키마 없어도 단독 실행 가능(멱등)
        for fp in iter_labels([Path(d) for d in labeldirs]):
            if limit and done >= limit:
                break
            doc = json.loads(fp.read_text(encoding="utf-8"))
            oid = str(doc.get("dataset", {}).get("dataset.id"))
            name = doc["dataset"]["dataset.name"] + ".jpg"
            poly = _polygon(doc)
            data = src.get(name)
            if data is None or poly is None:
                missing += 1
                continue
            colors = extract_colors(crop_polygon(data, poly), n=top_k)
            conn.execute("DELETE FROM item_colors WHERE item_id = ?", (oid,))
            for rank, (hx, nm, ratio) in enumerate(colors, 1):
                buf.append((oid, rank, hx, nm, round(ratio, 4)))
            done += 1
            if len(buf) >= 500:
                conn.executemany(_INSERT, buf)
                buf.clear()
        if buf:
            conn.executemany(_INSERT, buf)
        conn.commit()
    finally:
        conn.close()
    return done, missing


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="clothing_items → item_colors(색 비율)")
    ap.add_argument("labeldirs", nargs="+", help="라벨 JSON 디렉토리(폴리곤용)")
    ap.add_argument("--images", nargs="+", required=True, help="원천 zip 또는 폴더")
    ap.add_argument("--dest", default=str(_DATA / "clothing.db"))
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0, help="0 = 전체")
    args = ap.parse_args()
    done, missing = build(
        args.labeldirs, args.images, Path(args.dest),
        top_k=args.top_k, limit=args.limit,
    )
    logger.info("item_colors 적재: done=%d missing=%d → %s", done, missing, args.dest)


if __name__ == "__main__":
    main()
