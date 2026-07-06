"""제품샷 업로더 — WebP 변환 순수 로직."""

import io

from PIL import Image
from scripts import upload_item_images as u


def test_to_webp_shrinks_and_is_valid() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (768, 768), (10, 20, 30)).save(buf, "PNG")
    png = buf.getvalue()
    webp = u.to_webp(png, quality=82)
    assert Image.open(io.BytesIO(webp)).format == "WEBP"
    assert len(webp) < len(png)  # 단색이라도 WebP 가 작다
