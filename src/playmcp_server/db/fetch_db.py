"""R2 에 배포된 outfits DB 를 내려받아 검증·설치한다.

CLI:  python -m playmcp_server.db.fetch_db [--dest <경로>] [--manifest <경로>]

동봉 매니페스트(data/db_manifest.json)의 url 에서 스트리밍 다운로드하고
SHA-256 을 검증한 뒤 원자적으로(dest 옆 임시파일 → rename) 설치한다.
이미 dest 가 존재하고 체크섬이 일치하면 아무것도 하지 않는다(멱등).
DB 는 git/패키지에 동봉하지 않는다 — GitHub 100MB 한도·LFS 함정 회피.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import urllib.request
from pathlib import Path

logger = logging.getLogger("playmcp_server.db.fetch_db")

_DATA = Path(__file__).resolve().parent.parent / "data"
_DEFAULT_MANIFEST = _DATA / "db_manifest.json"
_DEFAULT_DEST = _DATA / "clothing.db"

_CHUNK = 1 << 20  # 1MiB

# r2.dev 는 기본 Python-urllib User-Agent 를 403 으로 차단한다 → 명시 UA 필수.
_USER_AGENT = "playmcp-server-fetch/1.0"


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(path: Path = _DEFAULT_MANIFEST) -> dict:
    """매니페스트(JSON: url, sha256, size)를 읽는다. 없으면 fail-fast."""
    if not path.exists():
        raise FileNotFoundError(f"DB 매니페스트가 없습니다: {path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for key in ("url", "sha256", "size"):
        if key not in manifest:
            raise ValueError(f"매니페스트에 '{key}' 가 없습니다: {path}")
    return manifest


def fetch(manifest: dict, dest: Path = _DEFAULT_DEST) -> bool:
    """매니페스트대로 DB 를 내려받아 dest 에 설치한다.

    Returns: 실제로 내려받았으면 True, 이미 최신이라 건너뛰었으면 False.
    체크섬 불일치 시 임시파일을 지우고 ValueError.
    """
    expected = manifest["sha256"]
    if dest.exists() and _sha256_of(dest) == expected:
        logger.info("이미 최신입니다: %s", dest)
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".db.part")
    h = hashlib.sha256()
    logger.info("다운로드: %s (%d bytes)", manifest["url"], manifest["size"])
    req = urllib.request.Request(
        manifest["url"], headers={"User-Agent": _USER_AGENT}
    )
    with urllib.request.urlopen(req) as resp, tmp.open("wb") as out:
        while chunk := resp.read(_CHUNK):
            h.update(chunk)
            out.write(chunk)
    got = h.hexdigest()
    if got != expected:
        tmp.unlink(missing_ok=True)
        raise ValueError(
            f"체크섬 불일치: 기대 {expected[:12]}…, 실제 {got[:12]}… — "
            "다운로드가 손상됐거나 매니페스트가 낡았습니다."
        )
    tmp.replace(dest)
    logger.info("설치 완료: %s", dest)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    parser = argparse.ArgumentParser(description="R2 에서 outfits DB 내려받기")
    parser.add_argument("--dest", default=str(_DEFAULT_DEST))
    parser.add_argument("--manifest", default=str(_DEFAULT_MANIFEST))
    args = parser.parse_args()
    manifest = load_manifest(Path(args.manifest))
    fetch(manifest, Path(args.dest))


if __name__ == "__main__":
    main()
