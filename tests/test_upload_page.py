"""/upload 페이지 개선 + resolve_public_base 검증.

설계 근거: docs/superpowers/specs/2026-07-07-image-upload-tool-design.md (3.2, 3.3)
"""

from __future__ import annotations

import pytest

from playmcp_server.web import upload

# --- resolve_public_base --------------------------------------------------


class _FakeURL:
    def __init__(self, scheme: str) -> None:
        self.scheme = scheme


class _FakeRequest:
    """resolve_public_base 가 요구하는 최소 인터페이스만 흉내낸다."""

    def __init__(self, headers: dict[str, str], scheme: str = "http") -> None:
        self.headers = headers
        self.url = _FakeURL(scheme)


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    yield


def test_resolve_public_base_env_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test/")
    req = _FakeRequest({"Host": "should-be-ignored.example"})
    assert upload.resolve_public_base(req) == "https://example.test"


def test_resolve_public_base_env_wins_even_without_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")
    assert upload.resolve_public_base(None) == "https://example.test"


def test_resolve_public_base_uses_forwarded_headers() -> None:
    req = _FakeRequest(
        {
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "coach.example.com",
            "Host": "internal-host:8000",
        }
    )
    assert upload.resolve_public_base(req) == "https://coach.example.com"


def test_resolve_public_base_falls_back_to_host_header() -> None:
    req = _FakeRequest({"Host": "coach.example.com"}, scheme="https")
    assert upload.resolve_public_base(req) == "https://coach.example.com"


def test_resolve_public_base_falls_back_to_request_scheme() -> None:
    req = _FakeRequest({"Host": "coach.example.com"}, scheme="http")
    assert upload.resolve_public_base(req) == "http://coach.example.com"


def test_resolve_public_base_none_without_env_or_request() -> None:
    assert upload.resolve_public_base(None) is None


def test_resolve_public_base_none_when_request_has_no_host() -> None:
    req = _FakeRequest({})
    assert upload.resolve_public_base(req) is None


def test_resolve_public_base_dedupes_comma_separated_forwarded_host() -> None:
    req = _FakeRequest(
        {"X-Forwarded-Host": "h.example, h.example", "X-Forwarded-Proto": "https"}
    )
    assert upload.resolve_public_base(req) == "https://h.example"


def test_resolve_public_base_defaults_to_https_when_forwarded_host_present() -> None:
    """X-Forwarded-Proto 부재 시 내부 스킴(http)이 아니라 https 로 기본값."""
    req = _FakeRequest({"X-Forwarded-Host": "coach.example.com"}, scheme="http")
    assert upload.resolve_public_base(req) == "https://coach.example.com"


def test_resolve_public_base_uses_comma_separated_forwarded_proto() -> None:
    req = _FakeRequest(
        {"X-Forwarded-Host": "coach.example.com", "X-Forwarded-Proto": "https, https"}
    )
    assert upload.resolve_public_base(req) == "https://coach.example.com"


def test_resolve_public_base_regression_kakaocloud_duplicated_host() -> None:
    """실제 배포에서 관측된 버그: 콤마 중복 호스트 + 프로토 헤더 부재."""
    dup_host = (
        "main-mcp.playmcp-endpoint.kakaocloud.io,"
        "main-mcp.playmcp-endpoint.kakaocloud.io"
    )
    req = _FakeRequest({"X-Forwarded-Host": dup_host}, scheme="http")
    result = upload.resolve_public_base(req)
    assert result == "https://main-mcp.playmcp-endpoint.kakaocloud.io"
    assert "," not in result


# --- /upload 폼 페이지 -------------------------------------------------


def test_upload_form_has_file_input_and_button() -> None:
    html = upload._UPLOAD_FORM
    assert 'type="file"' in html
    assert "<button" in html
    assert "업로드" in html


# --- 결과 페이지(_result_html) ------------------------------------------


def test_result_html_contains_url_copy_button_and_expiry_notice() -> None:
    url = "https://example.test/i/abc123"
    html = upload._result_html(url)
    assert url in html
    assert "복사" in html
    assert "navigator.clipboard.writeText" in html
    assert "10분" in html
