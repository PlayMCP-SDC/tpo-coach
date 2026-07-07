"""이미지 업로드 라우트 + 메모리 store.

MCP 도구는 사용자 사진을 직접 못 받는다(입력은 JSON 문자열뿐). 그래서 사진은
별도 HTTP 경로(/upload)로 받아 메모리에 저장하고, 도구에는 그 참조(URL/토큰)만 준다.
근거: docs/idea/image-input.md

저장 방식은 단일 인스턴스 전제의 메모리 store + 짧은 TTL.
프라이버시: EXIF 제거 · 처리 후 짧은 TTL 로 폐기 · 바이트 미로깅.
"""

from __future__ import annotations

import io
import logging
import os
import secrets
import time
from typing import Any

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

logger = logging.getLogger("playmcp_server.web.upload")

MAX_BYTES = 10 * 1024 * 1024  # 10MB
TTL_SECONDS = 600  # 10분
MAX_EDGE = 1024  # 긴 변 리사이즈 한도(px)

# token -> (jpeg_bytes, expires_at)
_store: dict[str, tuple[bytes, float]] = {}


def _sweep() -> None:
    """만료된 항목을 store 에서 제거한다."""
    now = time.time()
    for token in [t for t, (_, exp) in _store.items() if exp < now]:
        _store.pop(token, None)


def store_image(data: bytes, ttl: float = TTL_SECONDS) -> str:
    """바이트를 저장하고 접근 토큰을 돌려준다."""
    _sweep()
    token = secrets.token_urlsafe(12)
    _store[token] = (data, time.time() + ttl)
    return token


def get_image_bytes(token: str) -> bytes | None:
    """토큰으로 바이트를 돌려준다. 만료/부재면 None."""
    _sweep()
    item = _store.get(token)
    if item is None or item[1] < time.time():
        _store.pop(token, None)
        return None
    return item[0]


def _first(v: str | None) -> str | None:
    """콤마로 구분된 헤더 값(멀티 프록시 hop)에서 첫 항목만 취한다."""
    if not v:
        return v
    return v.split(",")[0].strip()


def resolve_public_base(request: Any | None) -> str | None:
    """도구가 안내할 이 서버의 공개 base URL 을 구한다.

    결정 순서(3.2 참고):
    1. env `PUBLIC_BASE_URL` 이 있으면 그것(있을 때만 override).
    2. 없고 `request` 가 있으면 요청 헤더에서 동적 추출:
       - X-Forwarded-Proto / X-Forwarded-Host / Host 는 여러 프록시 hop 을
         거치며 콤마로 나열될 수 있어(`"host, host"`) 첫 항목만 사용한다.
       - host = X-Forwarded-Host(없으면 Host) → 없으면 None.
       - proto = X-Forwarded-Proto 가 있으면 그 값, 없고 X-Forwarded-Host 가
         있으면(공개 ingress 뒤라는 뜻) "https" 로 기본값, 그마저 없으면
         request.url.scheme(내부 스킴) 로 폴백.
    3. 둘 다 없으면 None(stdio 등 요청 컨텍스트 없는 환경).

    `request` 는 `.headers`(대소문자 무관 매핑) 와 `.url.scheme` 를 갖는
    아무 객체여도 된다(테스트에서는 Starlette Request 대신 가짜 객체 사용 가능).
    """
    env_base = os.environ.get("PUBLIC_BASE_URL")
    if env_base:
        return env_base.rstrip("/")

    if request is None:
        return None

    headers = request.headers
    fwd_host = _first(headers.get("X-Forwarded-Host"))
    fwd_proto = _first(headers.get("X-Forwarded-Proto"))
    host = fwd_host or _first(headers.get("Host"))
    if not host:
        return None

    if fwd_proto:
        proto = fwd_proto
    elif fwd_host:
        proto = "https"
    else:
        proto = request.url.scheme

    return f"{proto}://{host}".rstrip("/")


def _process_image(raw: bytes) -> bytes:
    """검증 + EXIF 제거 + 리사이즈 + JPEG 재인코딩. 이미지가 아니면 ValueError."""
    from PIL import Image, ImageOps

    try:  # 선택: 아이폰 HEIC 지원
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass

    try:
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as exc:
        raise ValueError("not an image") from exc

    img.thumbnail((MAX_EDGE, MAX_EDGE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)  # 재인코딩으로 메타데이터 자연 제거
    return buf.getvalue()


_STYLE = """
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; display: flex; align-items: center;
    justify-content: center; padding: 24px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
      "Apple SD Gothic Neo", "Malgun Gothic", sans-serif;
    background: #f4f5f7; color: #1c1e21;
  }
  @media (prefers-color-scheme: dark) {
    body { background: #16171a; color: #f0f0f0; }
    .card { background: #232427 !important; }
    .link-box { background: #1c1d20 !important; border-color: #3a3b3e !important; }
  }
  .card {
    width: 100%; max-width: 420px; background: #fff; border-radius: 16px;
    padding: 28px 24px; box-shadow: 0 4px 20px rgba(0,0,0,.08);
  }
  h1 { font-size: 1.25rem; margin: 0 0 18px; text-align: center; }
  .file-input {
    display: block; width: 100%; padding: 14px; margin-bottom: 14px;
    border: 2px dashed #c7cad1; border-radius: 10px; font-size: 1rem;
  }
  button, .btn {
    display: block; width: 100%; padding: 14px; font-size: 1.05rem;
    font-weight: 600; border: none; border-radius: 10px;
    background: #2563eb; color: #fff; cursor: pointer;
  }
  button:active, .btn:active { background: #1d4ed8; }
  .hint { font-size: .85rem; color: #6b7280; text-align: center; margin-top: 16px; }
  .steps {
    font-size: .9rem; line-height: 1.6; margin: 0 0 18px;
    padding-left: 0; list-style: none;
  }
  .steps li { margin-bottom: 4px; }
  .link-box {
    display: block; width: 100%; padding: 12px; margin-bottom: 14px;
    background: #f4f5f7; border: 1px solid #e2e4e8; border-radius: 10px;
    font-size: .85rem; word-break: break-all; font-family: ui-monospace, monospace;
  }
  .copy-btn { margin-bottom: 14px; }
  .copied { background: #16a34a !important; }
</style>
"""

_UPLOAD_FORM = (
    "<!doctype html><meta charset=\"utf-8\">"
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    "<title>DressSense — 이미지 업로드</title>"
    f"{_STYLE}"
    '<div class="card">'
    "<h1>👕 DressSense 사진 업로드</h1>"
    '<ol class="steps">'
    "<li>① 옷 사진을 선택하세요</li>"
    "<li>② 업로드 버튼을 누르세요</li>"
    "<li>③ 나온 링크를 채팅에 붙여넣으세요</li>"
    "</ol>"
    '<form method="post" enctype="multipart/form-data">'
    '<input class="file-input" type="file" name="f" accept="image/*" required>'
    "<button>업로드</button>"
    "</form>"
    '<p class="hint">분석 후 즉시 삭제 · 약 10분 후 자동 만료</p>'
    "</div>"
)


def _result_html(url: str) -> str:
    return (
        "<!doctype html><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>DressSense — 업로드 완료</title>"
        f"{_STYLE}"
        '<div class="card">'
        "<h1>✅ 업로드 완료</h1>"
        "<p>이 링크를 복사해 채팅에 붙여넣으세요:</p>"
        f'<code class="link-box" id="img-url">{url}</code>'
        '<button type="button" class="btn copy-btn" id="copy-btn" '
        "onclick=\""
        "navigator.clipboard.writeText(document.getElementById('img-url').textContent)"
        ".then(function(){"
        "var b=document.getElementById('copy-btn');"
        "b.textContent='복사됨 ✓';b.classList.add('copied');"
        "setTimeout(function(){b.textContent='복사하기';b.classList.remove('copied');},2000);"
        "}).catch(function(){"
        "var b=document.getElementById('copy-btn');"
        "b.textContent='복사 실패 — 직접 선택해 주세요';"
        "});"
        "\">복사하기</button>"
        '<p class="hint">약 10분 후 자동 만료·삭제됩니다</p>'
        "</div>"
    )


def register_routes(mcp: FastMCP) -> None:
    """업로드 관련 HTTP 라우트를 FastMCP(Starlette) 앱에 붙인다.

    streamable-http 전송일 때만 실제로 마운트된다(stdio 에선 무해).
    """

    @mcp.custom_route("/upload", methods=["GET"])
    async def upload_page(request: Request) -> Response:
        return HTMLResponse(_UPLOAD_FORM)

    @mcp.custom_route("/upload", methods=["POST"])
    async def upload(request: Request) -> Response:
        form = await request.form()
        field = form.get("f")
        if field is None or not hasattr(field, "read"):
            return HTMLResponse("파일을 선택해 주세요.", status_code=400)
        raw = await field.read()
        if len(raw) > MAX_BYTES:
            return HTMLResponse("파일이 너무 큽니다(최대 10MB).", status_code=413)
        try:
            clean = _process_image(raw)
        except ValueError:
            return HTMLResponse("이미지 파일이 아닙니다.", status_code=400)
        token = store_image(clean)
        url = f"{request.base_url}i/{token}"
        logger.info("image uploaded: token=%s bytes=%d", token, len(clean))
        return HTMLResponse(_result_html(url))

    @mcp.custom_route("/i/{token}", methods=["GET"])
    async def serve_image(request: Request) -> Response:
        data = get_image_bytes(request.path_params["token"])
        if data is None:
            return JSONResponse({"error": "expired or not found"}, status_code=404)
        return Response(data, media_type="image/jpeg")
