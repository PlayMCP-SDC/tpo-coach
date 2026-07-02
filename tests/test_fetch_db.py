"""fetch_db — 매니페스트 기반 다운로드·검증·설치."""

import hashlib
import json

import pytest

from playmcp_server.db import fetch_db


def _fake_remote(tmp_path, content: bytes):
    """로컬 파일을 file:// URL 로 서빙하는 매니페스트를 만든다."""
    src = tmp_path / "remote.db"
    src.write_bytes(content)
    return {
        "url": src.as_uri(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
    }


def test_fetch_downloads_and_installs(tmp_path) -> None:
    manifest = _fake_remote(tmp_path, b"SQLite format 3\x00hello")
    dest = tmp_path / "sub" / "clothing.db"
    assert fetch_db.fetch(manifest, dest) is True
    assert dest.read_bytes() == b"SQLite format 3\x00hello"
    assert not dest.with_suffix(".db.part").exists()  # 임시파일 정리


def test_fetch_skips_when_up_to_date(tmp_path) -> None:
    content = b"SQLite format 3\x00same"
    manifest = _fake_remote(tmp_path, content)
    dest = tmp_path / "clothing.db"
    dest.write_bytes(content)
    assert fetch_db.fetch(manifest, dest) is False  # 멱등 — 재다운로드 안 함


def test_fetch_rejects_checksum_mismatch(tmp_path) -> None:
    manifest = _fake_remote(tmp_path, b"good bytes")
    manifest["sha256"] = "0" * 64  # 낡은/틀린 매니페스트
    dest = tmp_path / "clothing.db"
    with pytest.raises(ValueError, match="체크섬 불일치"):
        fetch_db.fetch(manifest, dest)
    assert not dest.exists()  # 손상본을 설치하지 않는다
    assert not dest.with_suffix(".db.part").exists()


def test_load_manifest_validates_keys(tmp_path) -> None:
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"url": "x"}), encoding="utf-8")
    with pytest.raises(ValueError, match="sha256"):
        fetch_db.load_manifest(p)
    with pytest.raises(FileNotFoundError):
        fetch_db.load_manifest(tmp_path / "none.json")


def test_packaged_manifest_is_valid() -> None:
    # 동봉 매니페스트가 스키마를 만족하는지 (URL 형식 포함)
    m = fetch_db.load_manifest()
    assert m["url"].startswith("https://")
    assert len(m["sha256"]) == 64
    assert m["size"] > 0
