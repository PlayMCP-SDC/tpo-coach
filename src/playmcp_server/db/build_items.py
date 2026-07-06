"""AI-Hub 71501 '의류 통합 데이터' 라벨 JSON → clothing_items 적재.

한 라벨 JSON = 개별 의류 1점. metadata.clothes/model 에서 필요한 필드만 뽑아
우리 어휘로 정규화한다(성별·카테고리·색·계절). 라벨색 원문도 보존한다.

CLI:  python -m playmcp_server.db.build_items <라벨디렉토리> [<라벨디렉토리> ...] \
          [--dest data/clothing.db] [--url-base https://.../]

outfits 테이블은 건드리지 않는다(clothing_items 만 비우고 다시 적재 = 멱등).
image_url 은 id 로 조립('{base}/{id}.jpg'); base 없으면 객체 키만 저장(업로드 후 보정).
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from playmcp_server.db import schema

logger = logging.getLogger("playmcp_server.db.build_items")

_DATA = Path(__file__).resolve().parent.parent / "data"

# 영문 색 라벨 → 우리 16색 (71501 라벨은 아래 12색만 등장. 소문자/오타 흡수)
# 'Mixed'(멀티컬러)는 의도적으로 매핑하지 않는다 → color=NULL(색 조회에서 제외).
COLOR_EN_TO_KR: dict[str, str] = {
    "black": "검정", "white": "흰색", "gray": "회색", "grey": "회색",
    "blue": "파랑", "beige": "베이지", "brown": "갈색", "green": "초록",
    "pink": "분홍", "red": "빨강", "purple": "보라", "yellow": "노랑",
    "orange": "주황", "orenge": "주황",  # 오타 실측(71501)
}
GENDER_MAP: dict[str, str] = {"MALE": "남성", "FEMALE": "여성"}
GROUP_TO_CATEGORY: dict[str, str] = {
    "top": "top", "bottom": "bottom", "outer": "outer",
    "onepiece": "dress", "dress": "dress", "jumpsuit": "dress",
}
SEASON_MAP: dict[str, str] = {
    "spring&fall": "spring_fall", "summer": "summer", "winter": "winter",
}
CATEGORIES = frozenset({"top", "bottom", "outer", "dress"})


def _strip_digits(s: str) -> str:
    return re.sub(r"^\d+", "", s)


# onepiece 는 group_sub 형식이 아니라 단일 토큰: '03-1onepiece(dress)',
# '03-2onepiece(jumpsuite)'. 괄호 안이 세부 종류다.
_ONEPIECE_RE = re.compile(r"^[\d-]*onepiece\((\w+)\)$")


def parse_type(type_str: str) -> tuple[str, str]:
    """'02top_04shirt' → ('top','shirt'), '01outer_01coat' → ('outer','coat'),
    '03-1onepiece(dress)' → ('dress','dress')."""
    m = _ONEPIECE_RE.match(type_str or "")
    if m:
        # 데이터 원문 오타 'jumpsuite' 는 'jumpsuit' 로 정규화한다.
        sub = {"jumpsuite": "jumpsuit"}.get(m.group(1), m.group(1))
        return "dress", sub
    parts = (type_str or "").split("_")
    group = _strip_digits(parts[0]) if parts else ""
    sub = _strip_digits(parts[1]) if len(parts) > 1 else ""
    return GROUP_TO_CATEGORY.get(group, group), sub


# 기장 정규화 — 종류마다 데이터 형식이 다르다(상의=카테고리, 하의=cm 수치).
# 통일 3단계 숏|미디|롱 로 접는다(필터용). 경계는 71501 실측 분포 기반.
_TOP_LEN = {"crop": "숏", "normal": "미디", "long": "롱"}


def _bucket(cm: float, short_max: float, midi_max: float) -> str:
    """cm 수치 → 숏|미디|롱."""
    if cm < short_max:
        return "숏"
    return "미디" if cm <= midi_max else "롱"


def normalize_length(clothes: dict, category: str, subcategory: str) -> str | None:
    """metadata.clothes 에서 기장을 뽑아 숏|미디|롱 로 정규화(없으면 None).

    상의: top_length_type(crop/normal/long) 직매핑.
    팬츠: pants_length(cm) — 반바지<50, 미디 50~87, 롱>=88.
    스커트: skirt.length(cm) — 미니<45, 미디 45~70, 롱>70.
    원피스/아우터: 신뢰 가능한 기장 라벨 없음 → None.
    """
    def _cm(key: str) -> float | None:
        try:
            v = float(clothes.get(key))
            return v if v > 0 else None
        except (TypeError, ValueError):
            return None

    if category == "top":
        return _TOP_LEN.get(clothes.get("metadata.clothes.top_length_type"))
    if category == "bottom":
        if subcategory == "pants":
            cm = _cm("metadata.pants.pants_length")
            return _bucket(cm, 50, 87) if cm is not None else None
        if subcategory == "skirt":
            cm = _cm("metadata.skirt.length")
            return _bucket(cm, 45, 70) if cm is not None else None
    return None


def normalize_colors(raw: str | None) -> list[str]:
    """'White,Blue' → ['흰색','파랑'] (우리 16색, 중복 제거·순서 유지)."""
    out: list[str] = []
    for tok in (raw or "").split(","):
        kr = COLOR_EN_TO_KR.get(tok.strip().lower())
        if kr and kr not in out:
            out.append(kr)
    return out


class ParseError(ValueError):
    """라벨 JSON 이 기대 구조·어휘에서 벗어났을 때."""


def parse_item(doc: dict, *, now: str, url_base: str = "") -> dict:
    """71501 라벨 JSON → clothing_items 행 dict. 위반 시 ParseError."""
    ds = doc.get("dataset", {})
    model = doc.get("metadata.model", {})
    clothes = doc.get("metadata.clothes", {})

    oid = ds.get("dataset.id")
    if oid is None:
        raise ParseError("dataset.id 누락")
    oid = str(oid)

    category, subcategory = parse_type(clothes.get("metadata.clothes.type", ""))
    if category not in CATEGORIES:
        raise ParseError(f"카테고리 미매핑: {clothes.get('metadata.clothes.type')!r}")

    kr = normalize_colors(clothes.get("metadata.clothes.color"))
    label_color = clothes.get("metadata.clothes.color") or None
    name = ds.get("dataset.name", oid)
    shot = name.split("_")[4] if len(name.split("_")) > 4 else None

    return {
        "id": oid,
        "name": name,
        "category": category,
        "subcategory": subcategory or None,
        "gender": GENDER_MAP.get(model.get("metadata.model.gender", ""), "공용"),
        "color": kr[0] if kr else None,
        "colors": f",{','.join(kr)}," if kr else None,
        "label_color": label_color,
        "season": SEASON_MAP.get(clothes.get("metadata.clothes.season", "")) or None,
        "length": normalize_length(clothes, category, subcategory),
        "shot": shot,
        "image_url": f"{url_base.rstrip('/')}/{oid}.jpg" if url_base else f"{oid}.jpg",
        "src_path": ds.get("dataset.image_path", "").lstrip("./") or None,
        "width": ds.get("dataset.width"),
        "height": ds.get("dataset.height"),
        "source": "k-fashion-71501",
        "created_at": now,
        "updated_at": now,
    }


_COLS = (
    "id,name,category,subcategory,gender,color,colors,label_color,season,"
    "length,shot,image_url,src_path,width,height,source,created_at,updated_at,"
    "deleted_at"
)
_INSERT = (
    f"INSERT OR REPLACE INTO clothing_items ({_COLS}) VALUES ("
    ":id,:name,:category,:subcategory,:gender,:color,:colors,:label_color,:season,"
    ":length,:shot,:image_url,:src_path,:width,:height,:source,:created_at,"
    ":updated_at,NULL)"
)


def iter_json_files(dirs: list[Path]) -> Iterator[Path]:
    for d in dirs:
        yield from sorted(Path(d).rglob("*.json"))


def build(
    dirs: list[Path], dest: Path, *, url_base: str = "", batch: int = 1000
) -> tuple[int, int]:
    """dirs 의 71501 라벨을 clothing_items 로 적재. Returns (loaded, skipped).

    outfits 는 보존; clothing_items 만 비우고 다시 채운다(멱등).
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    loaded = skipped = 0
    conn = sqlite3.connect(dest)
    try:
        schema.init_schema(conn)
        conn.execute("DELETE FROM clothing_items")
        buf: list[dict] = []
        for fp in iter_json_files(dirs):
            try:
                row = parse_item(json.loads(fp.read_text(encoding="utf-8")),
                                 now=now, url_base=url_base)
            except (ParseError, json.JSONDecodeError, OSError) as e:
                skipped += 1
                logger.warning("스킵 %s: %s", fp.name, e)
                continue
            buf.append(row)
            if len(buf) >= batch:
                conn.executemany(_INSERT, buf)
                loaded += len(buf)
                buf.clear()
        if buf:
            conn.executemany(_INSERT, buf)
            loaded += len(buf)
        conn.commit()
    finally:
        conn.close()
    return loaded, skipped


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    ap = argparse.ArgumentParser(description="71501 라벨 → clothing_items")
    ap.add_argument("dirs", nargs="+", help="라벨 JSON 디렉토리(들)")
    ap.add_argument("--dest", default=str(_DATA / "clothing.db"))
    ap.add_argument("--url-base", default="", help="버킷 공개 base URL")
    args = ap.parse_args()

    loaded, skipped = build(
        [Path(d) for d in args.dirs], Path(args.dest), url_base=args.url_base
    )
    logger.info("clothing_items 적재: loaded=%d skipped=%d → %s",
                loaded, skipped, args.dest)


if __name__ == "__main__":
    main()
