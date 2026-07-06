"""outfits DB 를 Cloudflare R2 에 업로드하고 매니페스트를 갱신한다.

키는 내용 기반 버전(`db/clothing-<sha256 앞 12자리>.db`)이라 불변이고,
같은 내용을 다시 올리면 건너뛴다(멱등). 업로드 후 fetch_db 가 읽는
`src/playmcp_server/data/db_manifest.json` 을 갱신한다 — 이 파일만 커밋한다.

사용:
  uv run --extra upload python scripts/upload_db.py \\
      [--db src/playmcp_server/data/clothing.db] [--dry-run]

자격증명/버킷은 .env(또는 OS 환경변수):
  R2_ENDPOINT_URL, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET
공개 URL base 는 IMAGE_URL_BASE (이미지와 같은 pub 도메인).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger("upload_db")

_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_DB = _ROOT / "src" / "playmcp_server" / "data" / "clothing.db"
_MANIFEST = _ROOT / "src" / "playmcp_server" / "data" / "db_manifest.json"

_CHUNK = 1 << 20


def _load_env() -> None:
    """.env 를 읽어 환경변수에 채운다(python-dotenv 있으면)."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(override=False)


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    parser = argparse.ArgumentParser(description="outfits DB → R2 업로드")
    parser.add_argument("--db", default=str(_DEFAULT_DB))
    parser.add_argument("--manifest", default=str(_MANIFEST))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    _load_env()

    db = Path(args.db)
    manifest = Path(args.manifest)
    if not db.exists():
        raise SystemExit(f"DB 가 없습니다: {db}")
    url_base = os.environ.get("IMAGE_URL_BASE", "").rstrip("/")
    if not url_base:
        raise SystemExit("IMAGE_URL_BASE 가 필요합니다 (공개 pub 도메인)")

    sha = _sha256_of(db)
    size = db.stat().st_size
    key = f"db/{db.stem}-{sha[:12]}.db"
    url = f"{url_base}/{key}"
    logger.info("대상: %s (%d bytes, sha256 %s…)", key, size, sha[:12])

    if args.dry_run:
        logger.info("dry-run — 업로드/매니페스트 생략")
        return

    import boto3  # 선택 의존성 — uv run --extra upload

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["R2_ENDPOINT_URL"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
    )
    bucket = os.environ["R2_BUCKET"]
    try:
        s3.head_object(Bucket=bucket, Key=key)
        logger.info("이미 버킷에 있음 — 업로드 건너뜀 (내용 기반 키)")
    except s3.exceptions.ClientError:
        s3.upload_file(
            str(db), bucket, key,
            ExtraArgs={"ContentType": "application/vnd.sqlite3"},
        )
        logger.info("업로드 완료: %s", url)

    manifest.write_text(
        json.dumps(
            {"url": url, "sha256": sha, "size": size},
            ensure_ascii=False, indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    logger.info("매니페스트 갱신: %s", manifest)


if __name__ == "__main__":
    main()
