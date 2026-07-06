FROM python:3.12-slim

WORKDIR /app

# uv 바이너리 복사 (공식 권장 방식)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# 의존성 파일 먼저 복사 (레이어 캐시 활용). README.md 는 hatchling 빌드에 필요.
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/

# 패키지 설치
RUN uv pip install --system -e .

# outfits DB 는 git 에 없다 — R2 에서 내려받아 검증·설치 (매니페스트 기준).
RUN python -m playmcp_server.db.fetch_db
# 독립 하의 카탈로그(items_bottom.db) 도 별도 매니페스트로 내려받는다.
RUN python -m playmcp_server.db.fetch_db \
    --manifest src/playmcp_server/data/items_bottom_manifest.json \
    --dest src/playmcp_server/data/items_bottom.db
# 독립 상의/아우터 카탈로그(items_top.db) 도 별도 매니페스트로 내려받는다.
RUN python -m playmcp_server.db.fetch_db \
    --manifest src/playmcp_server/data/items_top_manifest.json \
    --dest src/playmcp_server/data/items_top.db

# Streamable HTTP + Stateless 모드로 기동 (PlayMCP in KC 요구사항)
ENV MCP_TRANSPORT=streamable-http \
    HOST=0.0.0.0 \
    PORT=8000

EXPOSE 8000

# 엔드포인트: http://<host>:8000/mcp
CMD ["playmcp-server"]
